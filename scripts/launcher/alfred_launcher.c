/* Alfred.app's one program (decision 0124).
 *
 * macOS gives Full Disk Access to a program, and to whatever that program
 * starts. The supervisor used to be started as Python itself, so the access
 * had to go to Python: every Python program on the Mac would have had it.
 * launchd now starts this instead. It starts the command it is given as a
 * child, passes on the signals launchd sends, waits, and exits as the child
 * did. The access is granted to Alfred.app and reaches only what Alfred runs.
 *
 * It reads no file, opens no socket and takes no setting: the command is its
 * arguments, and nothing else.
 *
 *   Alfred.app/Contents/MacOS/Alfred /path/to/python supervisor.py --repo ...
 */
#include <errno.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

extern char **environ;
static pid_t child = 0;

static void pass_on(int sig) {
    if (child > 0) kill(child, sig);
}

int main(int argc, char **argv) {
    if (argc < 2) {
        fprintf(stderr, "usage: Alfred <program> [arguments]\n");
        return 64;
    }
    struct sigaction act;
    memset(&act, 0, sizeof act);
    act.sa_handler = pass_on;
    sigemptyset(&act.sa_mask);
    int passed[] = {SIGTERM, SIGINT, SIGHUP, SIGQUIT, SIGUSR1, SIGUSR2};
    for (unsigned i = 0; i < sizeof passed / sizeof passed[0]; i++) sigaction(passed[i], &act, NULL);

    int err = posix_spawnp(&child, argv[1], NULL, NULL, argv + 1, environ);
    if (err != 0) {
        fprintf(stderr, "Alfred: could not start %s: %s\n", argv[1], strerror(err));
        return 127;
    }
    int status = 0;
    while (waitpid(child, &status, 0) < 0) {
        if (errno != EINTR) return 1;
    }
    if (WIFSIGNALED(status)) return 128 + WTERMSIG(status);
    return WEXITSTATUS(status);
}
