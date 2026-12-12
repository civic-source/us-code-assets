"""Conservative Linux memory headroom for the private hosted rehearsal."""
import re
from pathlib import Path


def require(ok, reason):
    if not ok:
        raise ValueError("memory evidence: " + reason)


def absolute(value):
    require(value.startswith("/") and str(Path(value)) == value
            and ".." not in Path(value).parts and "\\" not in value, "unsupported path")
    return Path(value)


def counter(value):
    require(re.fullmatch(r"[0-9]+", value), "invalid counter")
    return int(value)


def available_memory(proc=Path("/proc"), *, initial_namespace=None):
    if initial_namespace is None:
        # Linux include/linux/proc_ns.h: PROC_CGROUP_INIT_INO.
        initial_namespace = (proc / "self/ns/cgroup").stat().st_ino == 0xEFFFFFFB
    require(initial_namespace, "cannot inspect ancestors outside this namespace")

    host = re.findall(r"^MemAvailable:[ \t]+([0-9]+) kB$", (proc / "meminfo").read_text(), re.M)
    require(len(host) == 1, "MemAvailable")
    available = int(host[0]) * 1024
    memberships = {}
    for line in (proc / "self/cgroup").read_text().splitlines():
        number, controllers, path = line.split(":", 2)
        counter(number)
        if "memory" in controllers.split(","):
            require(number != "0", "v1 hierarchy")
            version = "v1"
        elif number == "0" and not controllers:
            version = "v2"
        else:
            continue
        require(version not in memberships, "duplicate membership")
        memberships[version] = absolute(path)
    require(memberships, "missing memory membership")
    # On a hybrid host an attached v1 memory controller owns memory accounting.
    version = "v1" if "v1" in memberships else "v2"
    group = memberships[version]
    views = []
    all_mounts = []
    for line in (proc / "self/mountinfo").read_text().splitlines():
        before, after = line.split(" - ")
        fields = before.split()
        fs, _, options = after.split()
        mount = Path(fields[4])
        all_mounts.append(mount)
        if ((version == "v2" and fs == "cgroup2") or
                (version == "v1" and fs == "cgroup" and "memory" in options.split(","))):
            views.append((absolute(fields[3]), absolute(fields[4]), fields[2]))
    require(len({dev for _, _, dev in views}) == 1, "missing or competing hierarchy")
    require(any(root == Path("/") for root, _, _ in views), "invisible ancestors")
    depth = 0
    for owner in (group, *group.parents):
        visible = [(root, mount) for root, mount, _ in views if owner.is_relative_to(root)]
        require(visible, "invisible ancestor")
        most_specific = max(len(root.parts) for root, _ in visible)
        choices = [(root, mount) for root, mount in visible if len(root.parts) == most_specific]
        require(len(choices) == 1, "ambiguous mount")
        root, mount = choices[0]
        node = mount / owner.relative_to(root)
        require(all_mounts.count(mount) == 1 and not any(
            other != mount and other.is_relative_to(mount) and node.is_relative_to(other)
            for other in all_mounts), "obscured mount")
        if version == "v2" and owner == Path("/"):
            require("memory" in (node / "cgroup.controllers").read_text().split(), "root controller")
            continue
        limit, usage = (("memory.max", "memory.current") if version == "v2" else
                        ("memory.limit_in_bytes", "memory.usage_in_bytes"))
        bound = (node / limit).read_text().strip()
        used = counter((node / usage).read_text().strip())
        if version != "v2" or bound != "max":
            available = min(available, max(0, counter(bound) - used))
        depth += 1
    return available, version, depth
