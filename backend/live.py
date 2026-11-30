"""
Process a batch while it is still uploading.

From another computer the upload can take minutes, and the server used to sit
idle until the last photo arrived; only then did detection and the overlap
check start, one after the other. Now the first upload request starts a
worker thread for its batch that:

  1. runs the model on photos as they arrive (BATCH_SIZE at a time, in
     upload order), saving their boxes straight away;
  2. prepares the overlap check for them: each photo is described and matched
     against every photo before it (ml.overlap.OverlapMatcher). This runs in
     a second thread whenever the model is idle (waiting for more photos, or
     finished), so the two never compete for the CPU.

When the browser says the upload is finished (POST /run-inference) the worker
does whatever is left and marks the batch done; the overlap check then only
has to confirm the pairs it already found (seconds instead of minutes).

The results are the same as processing everything at the end: each photo's
detections don't depend on the others, and the matcher gives exactly what
find_overlaps would on the final list of photos.

Safe to lose: if the server restarts, the next upload or /run-inference
starts a new worker, which picks up every photo not processed yet
(Image.inference_done) and matches the photos it never saw at the end.
"""

from __future__ import annotations

import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from sqlalchemy.orm import Session

from models import Batch, Image

STORAGE_ROOT = Path(__file__).parent / "storage"

# A worker whose batch gets no new photos for this long stops (its matcher is
# kept, so a later upload or /run-inference carries on where it left off).
IDLE_STOP_SECONDS = 15 * 60


class _Live:
    def __init__(self, batch_id: int) -> None:
        from ml.overlap import OverlapMatcher

        self.batch_id = batch_id
        self.wake = threading.Event()
        self.final = False               # the browser has sent every photo
        self.final_at = 0.0              # when it said so (perf_counter)
        self.thread: threading.Thread | None = None
        self.matcher = OverlapMatcher()
        # Overlap matching runs in its own thread, but only while the model is
        # idle: running both at once made them fight over the CPU, so the
        # dashboard opened later and unpredictably (part 1 ZIP, 216 photos:
        # 31-55 s vs FEC Analyser's steady 28 s). From another computer the
        # model waits for each upload group, and matching fills those gaps; on
        # this laptop the upload is one request, so matching runs after the
        # model, like FEC Analyser. One worker, so chunks are matched in the
        # order they were detected: the same result either way.
        self.match_pool = ThreadPoolExecutor(1, thread_name_prefix=f"match-{batch_id}")
        self.holding = False             # this batch's model has work (see _models_busy)
        self.match_failed = False
        self.infer_seconds = 0.0         # time spent running the models
        self.first_at: float | None = None

    def match(self, items: list[tuple[int, str]]) -> None:
        """Queue photos for overlap matching (runs in match_pool)."""
        def run() -> None:
            if self.match_failed:
                return
            try:
                # Waits before each photo while any batch's model is running
                self.matcher.add(items, pause=_wait_models_idle)
            except Exception as e:
                # The overlap check then starts from scratch (find_overlaps)
                self.match_failed = True
                print(f"[live] batch {self.batch_id}: overlap matching failed ({e}); it will be redone at the end")
        self.match_pool.submit(run)


_lock = threading.Lock()

# How many batches' models have work right now. Overlap matching (of ANY
# batch) waits while this is above 0: a batch started while the previous one's
# overlap check was still matching opened in 42 s instead of 26 s.
_models_busy = 0
_models_gate = threading.Condition()


def _hold_models(live: "_Live", busy: bool) -> None:
    """Mark this batch's model as working (busy) or not."""
    global _models_busy
    if live.holding == busy:
        return
    live.holding = busy
    with _models_gate:
        _models_busy += 1 if busy else -1
        if _models_busy == 0:
            _models_gate.notify_all()


def _wait_models_idle() -> None:
    with _models_gate:
        _models_gate.wait_for(lambda: _models_busy == 0)
_live: dict[int, _Live] = {}
_matchers: dict[int, "_Live"] = {}       # finished batches (their matcher may still be matching), until dedup takes them


def _start(batch_id: int, final: bool) -> None:
    with _lock:
        live = _live.get(batch_id)
        if live is None:
            live = _live[batch_id] = _Live(batch_id)
        if final and not live.final:
            live.final = True
            live.final_at = time.perf_counter()
        if live.thread is None or not live.thread.is_alive():
            live.thread = threading.Thread(target=_work, args=(live,), name=f"live-{batch_id}", daemon=True)
            live.thread.start()
        live.wake.set()


def notify_upload(batch_id: int) -> None:
    """New photos were saved for this batch: process them now."""
    _start(batch_id, final=False)


def finalize(batch_id: int) -> None:
    """Every photo has been uploaded: finish the batch and mark it done."""
    _start(batch_id, final=True)


def take_matcher(batch_id: int):
    """
    The finished batch's overlap matcher (once), or None. Waits for it to
    finish matching the last photos: the batch is marked done as soon as the
    models finish (like FEC Analyser), and the overlap check, which runs in
    the background, waits here instead.
    """
    with _lock:
        live = _matchers.pop(batch_id, None)
    if live is None:
        return None
    t = time.perf_counter()
    live.match_pool.shutdown(wait=True)
    print(f"[live] batch {batch_id}: overlap check waited {time.perf_counter() - t:.1f}s for matching to catch up")
    return None if live.match_failed else live.matcher


def discard(batch_id: int) -> None:
    """Forget a batch (it is being deleted). A running worker stops on its own."""
    with _lock:
        live = _live.pop(batch_id, None)
        done = _matchers.pop(batch_id, None)
    if done is not None:
        done.match_pool.shutdown(wait=False, cancel_futures=True)
    if live is not None:
        live.final = True
        live.wake.set()
        live.match_pool.shutdown(wait=False, cancel_futures=True)


def _pending(db: Session, batch_id: int, limit: int) -> list[Image]:
    return (
        db.query(Image)
        .filter(Image.batch_id == batch_id, Image.inference_done == False)  # noqa: E712
        .order_by(Image.id)
        .limit(limit)
        .all()
    )


def _work(live: _Live) -> None:
    from database import SessionLocal
    from ml.detector import BATCH_SIZE, load_images
    from routers.inference import process_chunk

    batch_id = live.batch_id
    db: Session = SessionLocal()
    prefetch = ThreadPoolExecutor(1, thread_name_prefix=f"prefetch-{batch_id}")
    ahead: dict[tuple[int, ...], Future] = {}   # decoded next chunk, keyed by its image ids
    path_of = lambda img: str(STORAGE_ROOT / img.filepath)  # noqa: E731
    try:
        while True:
            live.wake.clear()
            if _live.get(batch_id) is not live:
                return  # batch deleted
            final = live.final  # read BEFORE looking for photos: once final, every upload is in
            todo = _pending(db, batch_id, 2 * BATCH_SIZE)
            if todo:
                chunk, nxt = todo[:BATCH_SIZE], todo[BATCH_SIZE:]
                key = tuple(i.id for i in chunk)
                decoded = ahead.pop(key, None) or prefetch.submit(load_images, [path_of(i) for i in chunk])
                ahead.clear()
                # Decode the next chunk while the models run on this one
                if nxt and (len(nxt) == BATCH_SIZE or final):
                    ahead[tuple(i.id for i in nxt)] = prefetch.submit(load_images, [path_of(i) for i in nxt])
                if live.first_at is None:
                    live.first_at = time.perf_counter()
                _hold_models(live, True)
                t = time.perf_counter()
                process_chunk(db, batch_id, chunk, [path_of(i) for i in chunk], decoded)
                live.infer_seconds += time.perf_counter() - t
                live.match([(i.id, path_of(i)) for i in chunk])
                continue
            _hold_models(live, False)  # nothing to detect right now: matching may run
            if final:
                _finish(db, live)
                return
            if not live.wake.wait(IDLE_STOP_SECONDS):
                with _lock:  # decided under the lock, so a wake-up can't slip in between
                    if live.wake.is_set() or live.final:
                        continue
                    live.thread = None
                print(f"[live] batch {batch_id}: no new photos for {IDLE_STOP_SECONDS // 60} min, worker stopped")
                return
    except Exception as e:
        print(f"[live] batch {batch_id} failed: {e}")
        db.rollback()
        if live.final:
            try:
                batch = db.query(Batch).filter(Batch.id == batch_id).first()
                if batch:
                    batch.status = "pending"
                    db.commit()
            except Exception:
                pass
    finally:
        _hold_models(live, False)  # never leave matching waiting on a stopped worker
        prefetch.shutdown(wait=False, cancel_futures=True)
        db.close()


def _finish(db: Session, live: _Live) -> None:
    batch_id = live.batch_id
    batch = db.query(Batch).filter(Batch.id == batch_id).first()
    if batch is None:
        return
    # Done as soon as the models are: the dashboard opens now, and the overlap
    # check (background, blue bar) waits for the matching to catch up.
    n = db.query(Image).filter(Image.batch_id == batch_id).count()
    waited = time.perf_counter() - live.final_at
    batch.processed_count = n
    # What the person waited for after the upload (shown as "Completed in")
    batch.elapsed_seconds = round(waited, 2)
    batch.status = "done"
    db.commit()
    print(
        f"[live] batch {batch_id}: {n} images done {waited:.1f}s after the upload finished "
        f"(models {live.infer_seconds:.1f}s; overlap matching runs while the model is idle, then in the background)"
    )
    with _lock:
        if _live.get(batch_id) is live:
            del _live[batch_id]
        _matchers[batch_id] = live

    # Overlap check: only confirming the pairs already matched is left
    try:
        from dedup import start_dedup_job
        start_dedup_job(batch_id)
    except Exception as e:
        print(f"[live] could not start dedup for batch {batch_id}: {e}")
