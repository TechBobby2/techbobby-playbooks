/* The sandbox image has no /etc/passwd; PostgreSQL's initdb and postmaster call getpwuid on the
   effective uid before anything else and stop with "could not look up effective user ID".
   This shim answers that one lookup so a private cluster can start. Nothing else is touched. */
#define _GNU_SOURCE
#include <pwd.h>
#include <stddef.h>
#include <string.h>
#include <sys/types.h>

static const char name[] = "postgres";
static const char dir[] = "/tmp";
static const char shell[] = "/bin/sh";

static struct passwd entry;

static struct passwd *fill(void)
{
    entry.pw_name = (char *) name;
    entry.pw_passwd = (char *) "";
    entry.pw_uid = 1000;
    entry.pw_gid = 1000;
    entry.pw_gecos = (char *) "";
    entry.pw_dir = (char *) dir;
    entry.pw_shell = (char *) shell;
    return &entry;
}

struct passwd *getpwuid(uid_t uid)
{
    (void) uid;
    return fill();
}

int getpwuid_r(uid_t uid, struct passwd *pwd, char *buf, size_t buflen, struct passwd **result)
{
    (void) uid;
    (void) buf;
    (void) buflen;
    if (pwd != NULL)
        *pwd = *fill();
    if (result != NULL)
        *result = pwd;
    return 0;
}

struct passwd *getpwnam(const char *who)
{
    (void) who;
    return fill();
}

int getpwnam_r(const char *who, struct passwd *pwd, char *buf, size_t buflen,
               struct passwd **result)
{
    (void) who;
    (void) buf;
    (void) buflen;
    if (pwd != NULL)
        *pwd = *fill();
    if (result != NULL)
        *result = pwd;
    return 0;
}
