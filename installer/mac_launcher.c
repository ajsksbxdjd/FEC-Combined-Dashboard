/* The front door of the universal "FEC Combined.app": starts the copy built
 * for this Mac's chip (Contents/Resources/arm64 or x86_64).
 *
 * It has to be a real program built for both chips (installer/make_universal_mac.sh
 * compiles it with -arch arm64 -arch x86_64). A shell script here makes Apple
 * Silicon Macs without Rosetta ask to install Rosetta before the app opens.
 */
#include <libgen.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/sysctl.h>
#include <unistd.h>

int main(int argc, char *argv[]) {
    char exe[PATH_MAX], real[PATH_MAX], target[PATH_MAX * 2];
    uint32_t size = sizeof exe;
    if (_NSGetExecutablePath(exe, &size) != 0 || realpath(exe, real) == NULL) {
        fprintf(stderr, "FEC Combined: can't find where the app is\n");
        return 1;
    }
    /* 1 on Apple Silicon, even if this program were running under Rosetta */
    int arm = 0;
    size_t len = sizeof arm;
    if (sysctlbyname("hw.optional.arm64", &arm, &len, NULL, 0) != 0) arm = 0;

    snprintf(target, sizeof target, "%s/../Resources/%s/FEC Combined.app/Contents/MacOS/FEC Combined",
             dirname(real), arm ? "arm64" : "x86_64");
    (void)argc;
    argv[0] = target;
    execv(target, argv);
    perror("FEC Combined: can't start the app");
    return 1;
}
