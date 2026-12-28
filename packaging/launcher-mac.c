#include <mach-o/dyld.h>
#include <libgen.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
int main(void) {
    char exe[PATH_MAX]; uint32_t size = sizeof(exe);
    if (_NSGetExecutablePath(exe, &size) != 0) return 1;
    char real[PATH_MAX];
    if (!realpath(exe, real)) return 1;
    // real = .../PhoneSync.app/Contents/MacOS/PhoneSync
    char *slash = strrchr(real, '/'); if (!slash) return 1; *slash = '\0'; // MacOS
    slash = strrchr(real, '/'); if (!slash) return 1; *slash = '\0';       // Contents
    char python[PATH_MAX], launcher[PATH_MAX], settings[PATH_MAX], dir[PATH_MAX];
    snprintf(python, sizeof(python), "%s/Resources/runtime/bin/python3.12", real);
    snprintf(launcher, sizeof(launcher), "%s/Resources/app/packaging/launcher.py", real);
    const char *home = getenv("HOME");
    if (home) {
        snprintf(dir, sizeof(dir), "%s/Library/Application Support/PhoneSync", home);
        char tmp[PATH_MAX]; snprintf(tmp, sizeof(tmp), "%s/Library/Application Support", home);
        mkdir(tmp, 0755); mkdir(dir, 0755);
        snprintf(settings, sizeof(settings), "%s/settings.json", dir);
        setenv("PHONESYNC_SETTINGS", settings, 1);
    }
    char *args[] = {python, launcher, NULL};
    execv(python, args);
    perror("PhoneSync: failed to start bundled Python");
    system("osascript -e 'display dialog \"PhoneSync could not start. Please delete it from Applications and download a fresh copy from getphonesync.pages.dev.\" with title \"PhoneSync\" buttons {\"OK\"}' >/dev/null 2>&1");
    return 1;
}
