"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

/** The workspace is /batches. Redirect in the browser, so this also works in the exported desktop app. */
export default function Home() {
  const router = useRouter();
  useEffect(() => { router.replace("/batches"); }, [router]);
  return null;
}
