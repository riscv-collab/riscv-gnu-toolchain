"""Build the libraries that the host programs use, as static libraries, for
--with-host-libs=static."""

import fcntl
import hashlib
import os
import platform
from contextlib import contextmanager
from functools import partial
from pathlib import Path

from host_tools import host_env
from runner import StepError, join_flags

GNU = "https://ftp.gnu.org/gnu"
GNU_MIRROR = "https://mirrors.kernel.org/gnu"
GITHUB = "https://github.com"

# name -> (URL, SHA-256).  scripts/build.mk says which one needs which.
LIBRARIES = {
    "zlib": (
        GITHUB + "/madler/zlib/releases/download/v1.3.1/"
        "zlib-1.3.1.tar.xz",
        "38ef96b8dfe510d42707d9c781877914792541133e1870841463bfa73f883e32"),
    "zstd": (
        GITHUB + "/facebook/zstd/releases/download/v1.5.7/"
        "zstd-1.5.7.tar.gz",
        "eb33e51f49a15e023950cd7825ca74a4a2b43db8354825ac24fc1b7ee09e6fa3"),
    "gmp": (
        GNU + "/gmp/gmp-6.3.0.tar.xz",
        "a3c2b80201b89e68616f4ad30bc66aee4927c3ce50e33929ca819d5c43538898"),
    "mpfr": (
        GNU + "/mpfr/mpfr-4.2.2.tar.xz",
        "b67ba0383ef7e8a8563734e2e889ef5ec3c3b898a01d00fa0a6869ad81c6ce01"),
    "mpc": (
        GNU + "/mpc/mpc-1.3.1.tar.gz",
        "ab642492f5cf882b74aa0cb730cd410a81edcdbec895183ce930e706c1c759b8"),
    "isl": (
        "https://libisl.sourceforge.io/isl-0.27.tar.xz",
        "6d8babb59e7b672e8cb7870e874f3f7b813b6e00e6af3f8b04f7579965643d5c"),
    "expat": (
        GITHUB + "/libexpat/libexpat/releases/download/R_2_7_1/"
        "expat-2.7.1.tar.xz",
        "354552544b8f99012e5062f7d570ec77f14b412a3ff5c7d8d0dae62c0d217c30"),
    "ncurses": (
        GNU + "/ncurses/ncurses-6.5.tar.gz",
        "136d91bc269a9a5785e5f9e980bc76ab57428f604ce3e5a5a90cebc767971cc6"),
    "libffi": (
        GITHUB + "/libffi/libffi/releases/download/v3.4.6/"
        "libffi-3.4.6.tar.gz",
        "b0dea9df23c863a7a50e825440f3ebffabd65df1497108e5d437747843895a4e"),
    "pcre2": (
        GITHUB + "/PCRE2Project/pcre2/releases/download/pcre2-10.44/"
        "pcre2-10.44.tar.bz2",
        "d34f02e113cf7193a1ebf2770d3ac527088d485d4e047ed10e5d217c6ef5de96"),
    # Later versions need a newer Meson and more libraries.
    "glib": (
        "https://download.gnome.org/sources/glib/2.82/"
        "glib-2.82.5.tar.xz",
        "05c2031f9bdf6b5aba7a06ca84f0b4aced28b19bf1b50c6ab25cc675277cbc3f"),
    "dtc": (
        "https://www.kernel.org/pub/software/utils/dtc/dtc-1.7.2.tar.xz",
        "92d8ca769805ae1f176204230438fe52808f4e1c7944053c9eec0e649b237539"),
    # The release file: GitLab makes "archive" files on demand, and they change.
    "libslirp": (
        "https://gitlab.freedesktop.org/-/project/2767/uploads/"
        "b663992b379b089759c20ef3ed5b76a2/libslirp-4.9.0.tar.xz",
        "118ff504fd4e2311343228a53884bead302c294bcc957a83ef80e02faa34959c"),
}

# GMP and others are not ready for C23.
CFLAGS = 'CFLAGS="-O2 -fPIC -std=gnu11"'

CONFIGURE_FLAGS = {
    "zlib": ["--static"],
    # GMP looks at the CPU, unless it gets a plain name.
    "gmp": ["--disable-shared",
            "--build=%s-pc-linux-gnu" % platform.machine()],
    # So do isl and libffi.
    "isl": ["--disable-shared", "--enable-portable-binary"],
    "libffi": ["--disable-shared", "--enable-portable-binary",
               "--disable-multi-os-directory", "--disable-docs"],
    "expat": ["--disable-shared", "--without-docbook", "--without-examples",
              "--without-tests"],
    # Use the terminal descriptions of the system, wherever they are.
    "ncurses": ["--without-shared", "--without-debug", "--without-ada",
                "--without-cxx", "--without-cxx-binding", "--without-manpages",
                "--without-progs", "--without-tests", "--enable-widec",
                "--enable-overwrite", "--disable-db-install",
                "--with-default-terminfo-dir=/usr/share/terminfo",
                "--with-terminfo-dirs=/etc/terminfo:/lib/terminfo:"
                "/usr/share/terminfo:/usr/lib/terminfo"],
}

MESON_FLAGS = {
    "glib": ["-Dselinux=disabled", "-Dlibmount=disabled", "-Dtests=false",
             "-Dglib_debug=disabled", "-Dintrospection=disabled",
             "-Dnls=disabled", "-Dman-pages=disabled"],
    "libslirp": [],
}


def fetch(run, config, url, sha256):
    """Download URL, if not done yet, and return the path of the file."""
    name = url.rsplit("/", 1)[1]
    if config.HOST_LIBS_SHARED_DIR:
        path = Path(config.HOST_LIBS_SHARED_DIR, "downloads", name)
    else:
        path = Path(config.builddir, "host-libs-downloads", name)
    if path.exists() and not run.dry_run and file_hash(path) == sha256:
        return path
    run.sh("mkdir -p %s" % path.parent)
    # Another build may use the same directory, so PATH must be complete.
    part = path.with_name("%s.%s-%d" % (name, platform.node(), os.getpid()))
    # A build has many downloads, so one that fails must not stop it.
    for source in [url.replace(GNU, GNU_MIRROR), url, url]:
        try:
            run.sh("%s %s > %s" % (config.FETCHER, source, part))
        except StepError:
            continue
        if run.dry_run:
            return path
        if file_hash(part) == sha256:
            part.replace(path)
            return path
        print("%s: wrong SHA-256, from %s" % (name, source), flush=True)
    if part.exists():
        part.unlink()
    raise StepError(1)


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@contextmanager
def locked(path):
    """Hold a lock on the file PATH, which other hosts may use too."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("waiting for another build: %s" % path, flush=True)
            fcntl.flock(file, fcntl.LOCK_EX)
        yield


def host_lib(run, config, name):
    """Build one library, unless a shared directory already has it."""
    if run.dry_run or not config.HOST_LIBS_SHARED_DIR:
        return build_host_lib(run, config, name)
    state = Path(config.HOST_LIBS_DIR, "state")
    done = state / (name + ".done")
    with locked(state / (name + ".lock")):
        if done.exists():
            print("%s: already in %s" % (name, config.HOST_LIBS_DIR),
                  flush=True)
            return
        build_host_lib(run, config, name)
        done.touch()


def build_host_lib(run, config, name):
    """Build one library in its own source tree."""
    prefix = config.HOST_LIBS_DIR
    archive = fetch(run, config, *LIBRARIES[name])
    run.new_dir()
    run.sh("tar -xf %s -C %s --strip-components=1" % (archive, run.name))
    run.sh("mkdir -p %s/include %s/lib" % (prefix, prefix))
    tools = host_env(config) + " " + CFLAGS
    if name in MESON_FLAGS:
        run.sh(join_flags("cd %s && %s %s setup build" % (
            run.name, host_env(config), config.MESON), [
                "--prefix=" + prefix,
                "--libdir=lib",
                "--default-library=static",
                "--buildtype=release",
                *MESON_FLAGS[name],
            ]))
        run.sh("%s -C %s/build install" % (config.NINJA, run.name))
    elif name == "zstd":
        run.make("-C lib", tools, "PREFIX=" + prefix, "install-static",
                 "install-includes", "install-pc")
    elif name == "dtc":
        # Only libfdt. The build tools have dtc itself.
        run.make(tools, "NO_PYTHON=1", "NO_YAML=1", "NO_VALGRIND=1",
                 "libfdt/libfdt.a")
        run.sh("cd %s/libfdt && cp libfdt.a %s/lib && "
               "cp fdt.h libfdt.h libfdt_env.h %s/include"
               % (run.name, prefix, prefix))
    else:
        run.configure(".", [
            "--prefix=" + prefix,
            "--libdir=%s/lib" % prefix,
            *CONFIGURE_FLAGS.get(name, ["--disable-shared"]),
        ], env=tools)
        run.make_install("install")
    if name == "ncurses":
        # The name that most programs look for.
        run.sh("ln -s -f libncursesw.a %s/lib/libncurses.a" % prefix)


HOST_LIB_STEPS = {"build-host-lib-" + name: partial(host_lib, name=name)
                  for name in LIBRARIES}
