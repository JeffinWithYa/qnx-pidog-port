// SPDX-License-Identifier: MIT
#include <iostream>
#include <sys/utsname.h>

int main()
{
    utsname target{};
    if (uname(&target) == -1) {
        std::cerr << "uname failed\n";
        return 1;
    }
    std::cout << target.sysname << ' ' << target.release << ' ' << target.machine << '\n';
}
