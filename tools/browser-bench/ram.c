/* Makes a program believe it runs on the phone: 3.6 GB of memory. Engines size
 * their caches and script heaps by it, and the test machine has 16 GB. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <sys/sysinfo.h>
#include <unistd.h>
#define TOTAL (3600UL << 20)

int sysinfo(struct sysinfo *info)
{
    int (*real)(struct sysinfo *) = (int (*)(struct sysinfo *))dlsym(RTLD_NEXT, "sysinfo");
    int answer = real(info);
    unsigned long unit = info->mem_unit ? info->mem_unit : 1;
    if (!answer) {
        info->totalram = TOTAL / unit;
        if (info->freeram > info->totalram)
            info->freeram = info->totalram / 2;
    }
    return answer;
}

long sysconf(int name)
{
    long (*real)(int) = (long (*)(int))dlsym(RTLD_NEXT, "sysconf");
    return name == _SC_PHYS_PAGES ? (long)(TOTAL / (unsigned long)real(_SC_PAGESIZE)) : real(name);
}
