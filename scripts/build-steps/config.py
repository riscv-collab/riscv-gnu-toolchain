"""The settings that the Makefile passes to a build step."""

PREFIX = "RGT_"


class ConfigError(Exception):
    pass


class Config:
    """Gives the Makefile variable FOO as config.FOO.

    The Makefile exports each variable in BUILD_VARS as RGT_FOO.  A value is
    shell text, as it was written on the make or configure command line.
    """

    def __init__(self, environ):
        self._vars = {name[len(PREFIX):]: value.strip()
                      for name, value in environ.items()
                      if name.startswith(PREFIX)}

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        try:
            return self._vars[name]
        except KeyError:
            raise ConfigError("%s is not set: add it to BUILD_VARS in "
                              "scripts/build.mk" % name) from None
