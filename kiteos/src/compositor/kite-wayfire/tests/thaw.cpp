// Which control group belongs to a process (kite-thaw.hpp).
#include "kite-thaw.hpp"

#include <cstdio>

static int failed = 0;

static void check(const std::string& cgroup, const std::string& want)
{
    const auto got = kite::freeze_file(cgroup, "/R");
    if (got != want)
    {
        std::fprintf(stderr, "%s: %s, not %s\n", cgroup.c_str(), got.c_str(), want.c_str());
        failed = 1;
    }
}

int main()
{
    const std::string user = "/user.slice/user-1000.slice/user@1000.service";
    check("0::" + user + "/app.slice/app-kite-kite\\x2dfiles-12.scope\n",
        "/R" + user + "/app.slice/app-kite-kite\\x2dfiles-12.scope/cgroup.freeze");
    check("0::" + user + "/app.slice/app-a.slice/app-a-1.scope/inner\n",
        "/R" + user + "/app.slice/app-a.slice/app-a-1.scope/cgroup.freeze");
    check("1:name=x:/y\n0::" + user + "/app.slice/x.service\n", "/R" + user + "/app.slice/x.service/cgroup.freeze");
    check("0::" + user + "/session.slice/pipewire.service\n", "");
    check("0::/user.slice/user-1000.slice/session-2.scope\n", "");
    check("0::" + user + "/app.slice/../session.slice/x.service\n", "");
    check("0::" + user + "/app.slice\n", "");
    check("", "");
    return failed;
}
