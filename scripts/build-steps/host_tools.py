"""Tell the packages which host tools to use.  All of them are absolute paths
from configure, so that PATH does not matter."""


def env(**variables):
    return " ".join('%s="%s"' % item for item in variables.items() if item[1])


def for_build(config):
    """What a package needs in addition when it does not run where it is
    built."""
    return {"CC_FOR_BUILD": config.BUILD_CC, "CXX_FOR_BUILD": config.BUILD_CXX}


def static_libs(config):
    """Whether the host programs use the static libraries of host_libs.py."""
    return config.WITH_HOST_LIBS == "static"


def host_env(config):
    """For the configure script of a program that runs on the host.  These are
    not arguments, because GCC stores its arguments."""
    return env(CC=config.HOST_CC, CXX=config.HOST_CXX, AR=config.HOST_AR,
               NM=config.HOST_NM, RANLIB=config.HOST_RANLIB,
               STRIP=config.HOST_STRIP,
               **for_build(config) if config.CONFIGURE_HOST else {})


def native_env(config):
    """For the configure script of a program that runs on the target."""
    return env(**for_build(config))
