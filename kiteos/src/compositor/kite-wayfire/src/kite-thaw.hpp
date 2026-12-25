// Lets a paused app go on. On a phone, apps off the screen are paused: every
// process of the app's systemd scope is stopped by the kernel (cgroup.freeze,
// see kitelife in the package kite-mobile). The compositor is the first to know
// that somebody wants such an app, so it writes the 0 itself instead of waiting
// for another program: a few microseconds, and never a "Not responding" for an
// app that was only paused. kitelife hears of it from the kernel.
//
// Only a unit below the user's app.slice is ever touched. On a computer that
// pauses nothing this is two small reads.
#pragma once

#include <algorithm>
#include <fcntl.h>
#include <string>
#include <sys/types.h>
#include <unistd.h>

namespace kite
{
// What /proc/PID/cgroup says (CGROUP) as the path of the unit's cgroup.freeze
// under ROOT, or "" for a process outside the app slice.
inline std::string freeze_file(const std::string& cgroup, const std::string& root = "/sys/fs/cgroup")
{
    const auto line = cgroup.rfind("0::/", 0) == 0 ? 0 : cgroup.find("\n0::/");
    if (line == std::string::npos)
    {
        return "";
    }

    const auto start = cgroup.find("::/", line) + 2;
    const std::string path = cgroup.substr(start, cgroup.find('\n', start) - start);
    const std::string slice = "/app.slice/";
    auto at = path.find(slice);
    if ((at == std::string::npos) || (path.find("..") != std::string::npos))
    {
        return "";
    }

    // The first scope or service below the slice: the app's own folder.
    for (at += slice.size(); at < path.size();)
    {
        const auto end  = std::min(path.find('/', at), path.size());
        const auto name = path.substr(at, end - at);
        for (const std::string kind : {".scope", ".service"})
        {
            if ((name.size() > kind.size()) && (name.compare(name.size() - kind.size(), kind.size(), kind) == 0))
            {
                return root + path.substr(0, end) + "/cgroup.freeze";
            }
        }

        at = end + 1;
    }

    return "";
}

// The control groups of process PID, as the kernel says them; "" when it has gone.
inline std::string cgroup_of(pid_t pid)
{
    char buffer[4096];
    const int proc = pid > 1 ? open(("/proc/" + std::to_string(pid) + "/cgroup").c_str(), O_RDONLY | O_CLOEXEC) : -1;
    if (proc < 0)
    {
        return "";
    }

    const auto size = read(proc, buffer, sizeof(buffer));
    close(proc);
    return size > 0 ? std::string(buffer, size) : "";
}

// True when the app of process PID was paused and goes on now.
inline bool thaw(pid_t pid)
{
    const std::string file = freeze_file(cgroup_of(pid));
    const int fd = file.empty() ? -1 : open(file.c_str(), O_RDWR | O_CLOEXEC);
    if (fd < 0)
    {
        return false;
    }

    char state = '0';
    const bool frozen = (pread(fd, &state, 1, 0) == 1) && (state == '1');
    const bool done   = frozen && (pwrite(fd, "0", 1, 0) == 1);
    close(fd);
    return done;
}
}
