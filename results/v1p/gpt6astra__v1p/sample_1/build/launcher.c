#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

#include "scheduler_embedded.h"

/*
 * Compile the Python implementation into the executable. Python 3 is an
 * explicitly available runtime in the assignment environment. This avoids
 * depending on the working directory or on an external scheduler.py at runtime.
 */
int main(int argc, char **argv)
{
    char **args = calloc((size_t)argc + 3, sizeof(*args));
    if (args == NULL) {
        perror("sched: calloc");
        return EXIT_FAILURE;
    }

    args[0] = (char *)"python3";
    args[1] = (char *)"-c";
    args[2] = (char *)scheduler_source;

    for (int i = 1; i < argc; ++i) {
        args[i + 2] = argv[i];
    }
    args[argc + 2] = NULL;

    execvp(args[0], args);

    perror("sched: could not execute python3");
    free(args);
    return EXIT_FAILURE;
}
