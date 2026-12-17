#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0
"""Read the Kbuild inputs Kleaf generated for the sm8750-modules DDK modules.

A ddk_module() builds through a Kbuild, Makefile and <module>.cflags that
Kleaf generates (<target>_makefiles/makefiles) and a .config from its
ddk_config (<target>_config/out_dir/.config). This collects them, after a
Kleaf build of the sun_perf targets, into one JSON model that gen_kbuild.py
turns into plain Kbuild files for a Lineage inline build.

Usage: harvest.py <bazel-bin> <kernel configs> <module list> <out.json>
  <kernel configs>: comma-separated configs listing every kernel and soc-repo
  symbol, set or not (Kleaf's dist/.config and the GKI kernel_aarch64 one);
  options none of them know are module-local.
  <module list>: module names to keep (one per line, no .ko), e.g. what ships.
"""

import json
import os
import re
import sys

# Kleaf package path prefix -> where it lives. "@modules" is the root of this
# repository, "@common" the kernel tree, "@soc" soc-repo.
PREFIXES = [
    ("vendor/oplus/sm8750-modules/", "@modules/"),
    ("vendor/qcom/opensource/", "@modules/qcom/opensource/"),
    ("vendor/nxp/opensource/", "@modules/nxp/opensource/"),
    ("vendor/oplus/kernel/", "@modules/oplus/kernel/"),
    ("vendor/oplus/sensor/", "@modules/oplus/sensor/"),
    ("vendor/oplus/secure/", "@modules/oplus/secure/"),
    ("vendor/oplus/hardware/", "@modules/oplus/hardware/"),
    ("soc-repo/", "@soc/"),
    ("common/", "@common/"),
]

BAZEL_OUT = re.compile(r"^bazel-out/[^/]+/bin/")


def map_path(path):
    path = BAZEL_OUT.sub("", path)
    for old, new in PREFIXES:
        if path == old.rstrip("/"):
            return new.rstrip("/")
        if path.startswith(old):
            return new + path[len(old):]
    return None


def load_config(path, with_unset=False):
    cfg = {}
    if not path or not os.path.exists(path):
        return cfg
    for line in open(path):
        m = re.match(r"^(CONFIG_\w+)=(.*)$", line)
        if m:
            cfg[m.group(1)] = m.group(2)
            continue
        m = re.match(r"^# (CONFIG_\w+) is not set$", line)
        if m and with_unset:
            cfg[m.group(1)] = "n"
    return cfg


def find_dirs(binroot, suffix):
    found = []
    for root, dirs, _ in os.walk(os.path.join(binroot, "vendor"), followlinks=True):
        if root.count(os.sep) - binroot.count(os.sep) > 10:
            dirs[:] = []
            continue
        for d in list(dirs):
            if d.endswith(suffix):
                found.append(os.path.relpath(os.path.join(root, d), binroot))
                dirs.remove(d)
            elif d.endswith(("_makefiles", "_config", "_dist", ".runfiles", "_internal")):
                dirs.remove(d)
    return found


def parse_flags(text):
    """Split a .cflags file; drop the DDK modinfo marker include."""
    toks, out = text.split(), []
    i = 0
    while i < len(toks):
        t = toks[i]
        if t == "-include" and i + 1 < len(toks):
            if not toks[i + 1].endswith("ddk_modinfo.c"):
                out += [t, toks[i + 1]]
            i += 2
            continue
        out.append(t)
        i += 1
    return out


def main():
    binroot, kconfigs, listfile, outfile = sys.argv[1:5]
    keep = {l.strip() for l in open(listfile) if l.strip()}
    kernel_cfg = {}
    for path in kconfigs.split(","):
        kernel_cfg.update(load_config(path, with_unset=True))

    targets = {}
    owner = {}  # module -> (mtime, target key): the newest Kbuild wins
    for d in find_dirs(binroot, "_makefiles"):
        mk = os.path.join(binroot, d, "makefiles")
        kbuild = os.path.join(mk, "Kbuild")
        if not os.path.exists(kbuild):
            continue
        text = open(kbuild).read()
        names = [os.path.basename(p) for p in re.findall(r"^obj-m \+= (\S+)\.o$", text, re.M)]
        if not keep & set(names):
            continue
        pkg_k, target = d.rsplit("/", 1)
        target = target[: -len("_makefiles")]
        pkg = map_path(pkg_k)
        if pkg is None:
            raise SystemExit(f"unmapped package {pkg_k}")
        key = f"{pkg}:{target}"
        mtime = os.path.getmtime(kbuild)
        if key in targets and targets[key]["mtime"] >= mtime:
            continue

        def readf(name, kind):
            p = os.path.join(mk, f"{name}.{kind}_shipped")
            return parse_flags(open(p).read()) if os.path.exists(p) else []

        generated = {}
        modules = {}
        for name in names:
            flags = {k: readf(name, k) for k in ("cflags", "asflags", "ldflags")}
            for toks in flags.values():
                for t in toks:
                    for p in re.findall(r"\$\(ROOT_DIR\)/(bazel-out/[^/]+/bin/\S+)", t):
                        f = os.path.join(binroot, BAZEL_OUT.sub("", p))
                        if os.path.isfile(f):
                            generated[map_path(p)] = open(f).read()
            modules[name] = dict(flags, keep=name in keep)

        makefile = open(os.path.join(mk, "Makefile")).read()
        deps = re.findall(
            r"^EXTRA_SYMBOLS \+= \$\(COMMON_OUT_DIR\)/(\S+)_Module\.symvers$", makefile, re.M
        )
        cfg = load_config(os.path.join(binroot, pkg_k, f"{target}_config", "out_dir", ".config"))
        targets[key] = {
            "pkg": pkg,
            "bazel_pkg": pkg_k,
            "target": target,
            "kbuild": text,
            "modules": modules,
            "deps": deps,
            "config": {k: v for k, v in cfg.items() if k not in kernel_cfg},
            "generated": generated,
            "mtime": mtime,
        }
        for name in names:
            if name not in owner or owner[name][0] < mtime:
                owner[name] = (mtime, key)

    # a target can appear under two Kleaf package paths; keep the newest
    for key in list(targets):
        t = targets[key]
        if not any(owner[n][1] == key for n, m in t["modules"].items() if m["keep"]):
            del targets[key]

    found = {n for t in targets.values() for n, m in t["modules"].items() if m["keep"]}
    missing = sorted(keep - found)
    json.dump({"targets": targets, "missing": missing}, open(outfile, "w"), indent=1, sort_keys=True)
    print(f"{len(targets)} targets, {len(found)} modules, {len(missing)} not found: {missing}")


if __name__ == "__main__":
    main()
