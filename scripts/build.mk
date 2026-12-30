# The rules to build and test the toolchain. The Makefile in the build directory
# includes this after config.mk, which has the settings from configure.

# CMake generator for the LLVM builds. Use Ninja for faster builds.
LLVM_GENERATOR ?= Ninja
# Most ninja builds do not use the make jobserver, so read -jN from MAKEFLAGS
# and pass it to ninja; else ninja uses all cores. Unix Makefiles gets -jN from
# the `+` recipe lines below, so it must not get -jN here.
LLVM_PARALLEL_JOBS ?= $(patsubst -j%,%,$(filter -j%,$(MAKEFLAGS)))
# Concurrent link jobs in the LLVM builds (Ninja only). Links are the memory
# peak of an LLVM build, so lower this where they exhaust the available RAM.
LLVM_PARALLEL_LINK_JOBS ?= 4
# Concurrent Flang compile jobs (Ninja only). Some Flang sources need a lot of
# memory to compile. Empty means one job for each 4 GiB of memory. The -j of
# the build still limits all jobs together.
FLANG_PARALLEL_COMPILE_JOBS ?=
ifeq ($(LLVM_GENERATOR),Ninja)
LLVM_BUILD_TOOL = $(NINJA) $(if $(LLVM_PARALLEL_JOBS),-j$(LLVM_PARALLEL_JOBS)) -C
else
LLVM_BUILD_TOOL = $(MAKE) -C
endif

ifeq ($(srcdir)/gcc,$(GCC_SRCDIR))
# We need a relative source dir for the gcc configure, to make msys2 mingw64
# builds work.  top_srcdir is relative if a relative path was used to run
# configure, otherwise absolute, so we have to check.
gccsrcdir := $(shell case $(top_srcdir) in \
		  ([\\/]* | ?:[\\/]*)  echo $(top_srcdir)/gcc ;; \
		  (*)  echo ../$(top_srcdir)/gcc ;; \
		esac)
else
gccsrcdir := $(abspath $(GCC_SRCDIR))
endif

SYSROOT := $(INSTALL_DIR)/sysroot
QEMU_EXTRA_CONFIGURE_FLAGS := $(if $(filter install-strip,$(INSTALL_TARGET)),-Dstrip=true) $(QEMU_EXTRA_CONFIGURE_FLAGS)

ifeq ($(ENABLED_LANGUAGES),)
	undefine ENABLED_LANGUAGES
endif

SHELL := /bin/sh

ifneq ($(HOST_TOOLCHAIN),)
PATH := $(HOST_TOOLCHAIN_PATH):$(PATH)
# Settings for the compiler of the host do not fit this one.
unexport AR AS CC CFLAGS CPATH CPP CPPFLAGS CXX CXXFLAGS C_INCLUDE_PATH \
	CPLUS_INCLUDE_PATH LD LDFLAGS LD_LIBRARY_PATH LD_RUN_PATH LIBRARY_PATH \
	LIBS NM RANLIB STRIP
endif

ifeq ($(WITH_HOST_LIBS),static)
unexport PKG_CONFIG PKG_CONFIG_PATH PKG_CONFIG_LIBDIR
ifneq ($(HOST_PKG_CONFIG_DIR),)
PATH := $(HOST_PKG_CONFIG_DIR):$(PATH)
endif
endif

PATH := $(INSTALL_DIR)/bin:$(PATH)

DEJAGNU_STAMP := stamps/build-dejagnu
ifneq ($(PREBUILT_DEJAGNU),)
DEJAGNU_STAMP :=
PATH := $(PREBUILT_DEJAGNU):$(PATH)
endif

# Check to see if we need wrapper scripts for awk/sed (which point to
# gawk/gsed on platforms where these aren't the default), otherwise
# don't override these as the wrappers don't always work.
ifneq ($(SED), $(shell realpath $(shell which sed)))
	PATH := $(builddir)/scripts/wrapper/sed:$(PATH)
endif
ifneq ($(AWK), $(shell realpath $(shell which awk)))
	PATH := $(builddir)/scripts/wrapper/awk:$(PATH)
endif

export PATH AWK SED

ifeq ($(MULTILIB_GEN),)
GCC_MULTILIB_FLAGS := $(MULTILIB_FLAGS)
else
NEWLIB_MULTILIB_NAMES := $(shell echo "$(MULTILIB_GEN)" | $(SED) 's/;/\n/g' | $(SED) '/^$$/d' | $(AWK) '{split($$0,a,"-"); printf "%s-%s", (NR==1?a[1]:" "a[1]),a[2]}')
GCC_MULTILIB_FLAGS := $(MULTILIB_FLAGS) --with-multilib-generator="$(MULTILIB_GEN)"
endif

arch_xlen = $(shell echo $(1) | tr A-Z a-z | sed 's/.*--with-arch=//' | sed -n \
	-e 's/^rv\([0-9][0-9]*\).*/\1/p' \
	-e 's/^\(rvi[0-9][0-9]*u\|rva[0-9][0-9]*u\|rvb[0-9][0-9]*u\)\([0-9][0-9]*\)\(_.*\)\{0,1\}$$/\2/p' \
	-e 's/^\(rva[0-9][0-9]*s\|rvb[0-9][0-9]*s\)\([0-9][0-9]*\)\(_.*\)\{0,1\}$$/\2/p' \
	| head -n 1)

XLEN := $(call arch_xlen,$(WITH_ARCH))
ifneq ($(XLEN),32)
	XLEN := 64
endif

ifeq ($(ENDIAN),big)
ENDIAN_POSTFIX := be
endif

make_tuple = riscv$(1)$(ENDIAN_POSTFIX)-unknown-$(2)
NEWLIB_TUPLE ?= $(call make_tuple,$(XLEN),elf)
PICOLIBC_TUPLE ?= $(call make_tuple,$(XLEN),elf)
LINUX_TUPLE  ?= $(call make_tuple,$(XLEN),linux-gnu)
MUSL_TUPLE ?= $(call make_tuple,$(XLEN),linux-musl)
UCLIBC_TUPLE ?= $(call make_tuple,$(XLEN),linux-uclibc)
TARGET_TUPLE := $($(shell echo $(DEFAULT_TARGET) | tr a-z A-Z)_TUPLE)

# When MULTILIB_GEN specifies code model variants (--cmodel), omit the global
# cmodel flag so GCC's multilib mechanism can set the correct -mcmodel per
# variant. Without this, -mcmodel=medlow in CFLAGS_FOR_TARGET overrides the
# per-variant flag GCC passes internally, causing crtbegin.o to always be compiled
# with medlow even in medany/large multilib directories.
ifneq (,$(findstring --cmodel,$(MULTILIB_GEN)))
CFLAGS_FOR_TARGET := $(CFLAGS_FOR_TARGET_EXTRA) $(DEBUG_INFO) $(TARGET_CFLAGS)
CXXFLAGS_FOR_TARGET := $(CXXFLAGS_FOR_TARGET_EXTRA) $(DEBUG_INFO) $(TARGET_CXXFLAGS)
ASFLAGS_FOR_TARGET := $(ASFLAGS_FOR_TARGET_EXTRA) $(DEBUG_INFO)
else
CFLAGS_FOR_TARGET := $(CFLAGS_FOR_TARGET_EXTRA) $(DEBUG_INFO) $(TARGET_CFLAGS) $(if $(CMODEL),-mcmodel=$(CMODEL))
CXXFLAGS_FOR_TARGET := $(CXXFLAGS_FOR_TARGET_EXTRA) $(DEBUG_INFO) $(TARGET_CXXFLAGS) $(if $(CMODEL),-mcmodel=$(CMODEL))
ASFLAGS_FOR_TARGET := $(ASFLAGS_FOR_TARGET_EXTRA) $(DEBUG_INFO) $(if $(CMODEL),-mcmodel=$(CMODEL))
endif
LLVM_TARGET_ARCH := $(patsubst --with-arch=%,%,$(WITH_ARCH))
LLVM_TARGET_ABI := $(patsubst --with-abi=%,%,$(WITH_ABI))
LLVM_TARGET_TUNE := $(patsubst --with-tune=%,%,$(WITH_TUNE))
# Clang does not support --with-isa-spec directly, so only forward arch/abi/tune.
LLVM_TARGET_FLAGS := $(if $(LLVM_TARGET_ARCH),-march=$(LLVM_TARGET_ARCH)) \
	$(if $(LLVM_TARGET_ABI),-mabi=$(LLVM_TARGET_ABI)) \
	$(if $(LLVM_TARGET_TUNE),-mtune=$(LLVM_TARGET_TUNE))
LLVM_CFLAGS_FOR_TARGET := $(strip $(LLVM_TARGET_FLAGS) $(CFLAGS_FOR_TARGET))
LLVM_CXXFLAGS_FOR_TARGET := $(strip $(LLVM_TARGET_FLAGS) $(CXXFLAGS_FOR_TARGET))
LLVM_ASMFLAGS_FOR_TARGET := $(LLVM_TARGET_FLAGS)
# --with-expat is required to enable XML support used by OpenOCD.
BINUTILS_TARGET_FLAGS := --with-expat=yes $(BINUTILS_TARGET_FLAGS_EXTRA)
BINUTILS_NATIVE_FLAGS := $(BINUTILS_NATIVE_FLAGS_EXTRA)
GDB_TARGET_FLAGS := --with-expat=yes $(GDB_TARGET_FLAGS_EXTRA)
GDB_NATIVE_FLAGS := $(GDB_NATIVE_FLAGS_EXTRA)

NEWLIB_TARGET_FLAGS := $(NEWLIB_TARGET_FLAGS_EXTRA)
NEWLIB_CC_FOR_TARGET ?= $(NEWLIB_TUPLE)-gcc
NEWLIB_CXX_FOR_TARGET ?= $(NEWLIB_TUPLE)-g++
NEWLIB_TARGET_BOARDS ?= $(shell $(srcdir)/scripts/generate_target_board \
  --sim-name riscv-sim \
  --cmodel $(CMODEL) \
  --build-arch-abi "$(NEWLIB_MULTILIB_NAMES)" \
  --extra-test-arch-abi-flags-list "$(EXTRA_MULTILIB_TEST)")

NEWLIB_NANO_TARGET_BOARDS ?= $(shell $(srcdir)/scripts/generate_target_board \
  --sim-name riscv-sim-nano \
  --cmodel $(CMODEL) \
  --build-arch-abi "$(NEWLIB_MULTILIB_NAMES)" \
  --extra-test-arch-abi-flags-list "$(EXTRA_MULTILIB_TEST)")

PICOLIBC_TARGET_FLAGS := $(PICOLIBC_TARGET_FLAGS_EXTRA)

GLIBC_TARGET_FLAGS := $(GLIBC_TARGET_FLAGS_EXTRA)
GLIBC_CC_FOR_TARGET ?= $(LINUX_TUPLE)-gcc
GLIBC_CXX_FOR_TARGET ?= $(LINUX_TUPLE)-g++
GLIBC_TARGET_BOARDS ?= $(shell $(srcdir)/scripts/generate_target_board \
  --sim-name riscv-sim \
  --cmodel $(CMODEL) \
  --build-arch-abi "$(GLIBC_MULTILIB_NAMES)" \
  --extra-test-arch-abi-flags-list "$(EXTRA_MULTILIB_TEST)")

MUSL_TARGET_FLAGS := $(MUSL_TARGET_FLAGS_EXTRA)
MUSL_CC_FOR_TARGET ?= $(MUSL_TUPLE)-gcc
MUSL_CXX_FOR_TARGET ?= $(MUSL_TUPLE)-g++

LLVM_CC_FOR_TARGET ?= $(INSTALL_DIR)/bin/clang
LLVM_CXX_FOR_TARGET ?= $(INSTALL_DIR)/bin/clang++

UCLIBC_TARGET_FLAGS := $(UCLIBC_TARGET_FLAGS_EXTRA)
UCLIBC_CC_FOR_TARGET ?= $(UCLIBC_TUPLE)-gcc
UCLIBC_CXX_FOR_TARGET ?= $(UCLIBC_TUPLE)-g++

PREPARATION_STAMP:=stamps/check-write-permission

all: $(DEFAULT_TARGET)
ifeq ($(ENABLE_HOST_GCC),yes)
PREPARATION_STAMP+= stamps/install-host-gcc
PATH := $(builddir)/install-host-gcc/bin:$(PATH)
HOST_CC := $(builddir)/install-host-gcc/bin/gcc
HOST_CXX := $(builddir)/install-host-gcc/bin/g++
GCC_CHECKING_FLAGS := $(GCC_CHECKING_FLAGS) --enable-werror-always
endif
ifeq ($(WITH_HOST_LIBS),static)
HOST_LIBS := zlib zstd gmp mpfr mpc isl expat ncurses
QEMU_HOST_LIBS := libffi pcre2 glib dtc libslirp
PREPARATION_STAMP += $(HOST_LIBS:%=stamps/build-host-lib-%)
endif
newlib: stamps/build-gcc-newlib-stage2
picolibc: stamps/build-gcc-picolibc-stage2
linux: stamps/build-gcc-linux-stage2
musl: stamps/build-gcc-musl-stage2
uclibc: stamps/build-gcc-uclibc-stage2
ifeq ($(ENABLE_GDB),yes)
newlib: stamps/build-gdb-newlib
picolibc: stamps/build-gdb-picolibc
linux: stamps/build-gdb-linux
musl: stamps/build-gdb-musl
uclibc: stamps/build-gdb-uclibc
endif
linux-native: stamps/build-gcc-linux-native
ifeq ($(ENABLE_LLVM),yes)
all: stamps/build-llvm-$(DEFAULT_TARGET)
newlib: stamps/build-llvm-newlib
linux: stamps/build-llvm-linux
musl: stamps/build-llvm-musl
ifeq ($(MULTILIB_FLAGS),--enable-multilib)
$(error "Setting multilib flags for LLVM builds is not supported.")
endif
endif

.PHONY: build-binutils build-gdb build-gcc1 build-libc build-gcc2 build-qemu build-llvm
build-binutils: stamps/build-binutils-$(DEFAULT_TARGET)
build-gdb: stamps/build-gdb-$(DEFAULT_TARGET)
build-gcc%: stamps/build-gcc-$(DEFAULT_TARGET)-stage%
ifeq ($(DEFAULT_TARGET),linux)
build-libc: $(addprefix stamps/build-glibc-linux-,$(GLIBC_BUILD_NAMES))
else
ifeq ($(DEFAULT_TARGET),musl)
build-libc: stamps/build-musl-linux
else
ifeq ($(DEFAULT_TARGET),uclibc)
build-libc: stamps/build-uclibc-linux
else
ifeq ($(DEFAULT_TARGET),picolibc)
build-libc: stamps/build-picolibc
else
build-libc: stamps/build-newlib stamps/build-newlib-nano \
	stamps/merge-newlib-nano
endif
endif
endif
endif
build-qemu: stamps/build-qemu
build-llvm: stamps/build-llvm-$(DEFAULT_TARGET)

REGRESSION_TEST_LIST = gcc

.PHONY: check
check: check-$(DEFAULT_TARGET)
.PHONY: check-linux check-newlib
check-linux: $(patsubst %,check-%-linux,$(REGRESSION_TEST_LIST))
check-newlib: $(patsubst %,check-%-newlib,$(REGRESSION_TEST_LIST))
check-newlib-nano: $(patsubst %,check-%-newlib-nano,$(REGRESSION_TEST_LIST))
.PHONY: check-gcc check-gcc-linux check-gcc-newlib check-gcc-newlib-nano
check-gcc: check-gcc-$(DEFAULT_TARGET)
check-gcc-linux: stamps/check-gcc-linux
check-gcc-newlib: stamps/check-gcc-newlib
check-gcc-newlib-nano: stamps/check-gcc-newlib-nano
.PHONY: check-glibc-linux
check-glibc-linux: $(addprefix stamps/check-glibc-linux-,$(GLIBC_BUILD_NAMES))
.PHONY: check-dhrystone check-dhrystone-linux check-dhrystone-newlib
check-dhrystone: check-dhrystone-$(DEFAULT_TARGET)
.PHONY: check-binutils check-binutils-linux check-binutils-newlib
check-binutils: check-binutils-$(DEFAULT_TARGET)
check-binutils-linux: stamps/check-binutils-linux
check-binutils-newlib: stamps/check-binutils-newlib
check-binutils-newlib-nano: stamps/check-binutils-newlib-nano
.PHONY: check-gdb check-gdb-linux check-gdb-newlib
check-gdb: check-gdb-$(DEFAULT_TARGET)
check-gdb-linux: stamps/check-gdb-linux
check-gdb-newlib: stamps/check-gdb-newlib
check-gdb-newlib-nano: stamps/check-gdb-newlib-nano

SMOKE ?= $(srcdir)/test/smoke/smoke.py
SMOKE_TARGETS := $(addprefix check-smoke-,newlib linux musl uclibc picolibc)
.PHONY: check-smoke $(SMOKE_TARGETS)
check-smoke: check-smoke-$(DEFAULT_TARGET)

# Some known failures depend on the default of the Linux compiler.
REPORT_DEFAULT_PIE := $(if $(filter --enable-default-pie,$(ENABLE_DEFAULT_PIE)),--default-pie)
.PHONY: report
report: report-$(DEFAULT_TARGET)
.PHONY: report-linux report-newlib report-newlib-nano
report-linux: $(patsubst %,report-%-linux,$(REGRESSION_TEST_LIST))
report-newlib: $(patsubst %,report-%-newlib,$(REGRESSION_TEST_LIST))
report-newlib-nano: $(patsubst %,report-%-newlib-nano,$(REGRESSION_TEST_LIST))
.PHONY: report-gcc
report-gcc: report-gcc-$(DEFAULT_TARGET)
.PHONY: report-dhrystone
report-dhrystone: report-dhrystone-$(DEFAULT_TARGET)
.PHONY: report-binutils
report-binutils: report-binutils-$(DEFAULT_TARGET)
.PHONY: report-gdb
report-gdb: report-gdb-$(DEFAULT_TARGET)

# The testsuites are only set up for newlib and glibc.
ifneq (,$(filter musl uclibc picolibc,$(DEFAULT_TARGET)))
NO_TEST_SUPPORT := check-$(DEFAULT_TARGET) report-$(DEFAULT_TARGET) \
	$(foreach c,gcc binutils gdb dhrystone, \
	  check-$(c)-$(DEFAULT_TARGET) report-$(c)-$(DEFAULT_TARGET))
.PHONY: $(NO_TEST_SUPPORT)
$(NO_TEST_SUPPORT):
	@echo "$@: tests are not supported for $(DEFAULT_TARGET)," \
	      "only for newlib and linux" >&2; exit 1
endif

# Add --fallback-arch to the simulator options of each target board. Some ld
# tests run programs without section headers, which have no arch attribute.
comma := ,
with_fallback_arch = $(foreach board,$(1),$(board)$(patsubst \
	-march=%,/gdb:sim$(comma)options=--fallback-arch=%, \
	$(filter -march=%,$(subst /, ,$(board)))))

.PHONY: build-sim
ifeq ($(SIM),qemu)
SIM_PATH:=$(srcdir)/scripts/wrapper/qemu
SIM_PREPARE:=PATH="$(SIM_PATH):$(PATH)" RISC_V_SYSROOT="$(SYSROOT)"
SIM_STAMP:= stamps/build-qemu
ifneq ($(PREBUILT_QEMU),)
SIM_PREPARE+=RISCV_EXEC_SIMULATOR_DIR="$(PREBUILT_QEMU)"
SIM_STAMP:=
endif
else
ifeq ($(SIM),spike)
# Using spike simulator.
SIM_PATH:=$(srcdir)/scripts/wrapper/spike
SIM_PREPARE:=PATH="$(SIM_PATH):$(PATH)" PK_PATH="$(INSTALL_DIR)/$(NEWLIB_TUPLE)/bin/"
SIM_STAMP:= stamps/build-spike
SIM_XLENS := $(foreach arch_abi,$(NEWLIB_MULTILIB_NAMES),$(call arch_xlen,$(word 1,$(subst -, ,$(arch_abi)))))
ifneq (,$(filter 32,$(SIM_XLENS)))
SIM_STAMP+= stamps/build-pk32
endif
ifneq (,$(filter 64,$(SIM_XLENS)))
SIM_STAMP+= stamps/build-pk64
endif
else
ifeq ($(SIM),gdb)
# Using gdb simulator.
SIM_PATH:=$(INSTALL_DIR)/bin
SIM_PREPARE:=
with_fallback_arch = $(1)
SMOKE_RUN = $(INSTALL_DIR)/bin/$(NEWLIB_TUPLE)-run
else
$(error "Only support SIM=spike, SIM=gdb or SIM=qemu (default).")
endif
endif
endif

SMOKE_RUN ?= $(srcdir)/scripts/riscv-exec/riscv-exec --backend=$(SIM)

build-sim: $(SIM_STAMP)

stamps/check-write-permission:
	mkdir -p $(INSTALL_DIR)/.test || \
		(echo "Sorry, you don't have permission to write to" \
		 "'$(INSTALL_DIR)'. Please make sure that the location is " \
		 "writable or use --prefix to specify another destination.'" \
		 && exit 1)
	rm -r $(INSTALL_DIR)/.test
	mkdir -p $(dir $@) && touch $@

# --with-prebuilt-toolchain: copy it, and build only COMPONENTS over it. The
# steps of all other components have nothing to do.
GCC_LIBCS := newlib picolibc linux musl uclibc
ifneq ($(PREBUILT_TOOLCHAIN),)
PREPARATION_STAMP += stamps/copy-prebuilt-toolchain
# Not every toolchain has a simulator, or DejaGnu.
prebuilt_sim = $(if $(and \
	$(wildcard $(PREBUILT_TOOLCHAIN)/bin/$(1)), \
	$(wildcard $(PREBUILT_TOOLCHAIN)/share/riscv-exec/$(2)-extensions.txt)),$(2))
COPIED_COMPONENTS := $(filter-out $(COMPONENTS), binutils gcc libc gdb llvm \
	$(call prebuilt_sim,qemu-riscv64,qemu) $(call prebuilt_sim,spike,spike) \
	$(if $(wildcard $(PREBUILT_TOOLCHAIN)/bin/runtest),dejagnu))
copied = $(filter $(1),$(COPIED_COMPONENTS))
COPIED_STEPS := \
	$(if $(call copied,binutils),$(GCC_LIBCS:%=build-binutils-%)) \
	$(if $(call copied,gcc),$(GCC_LIBCS:%=build-gcc-%-stage2)) \
	$(if $(call copied,gcc libc),$(GCC_LIBCS:%=build-gcc-%-stage1)) \
	$(if $(call copied,libc),build-linux-headers build-newlib \
	  build-newlib-nano merge-newlib-nano build-picolibc \
	  build-glibc-linux-headers $(GLIBC_BUILD_NAMES:%=build-glibc-linux-%) \
	  build-musl-linux-headers build-musl-linux build-uclibc-linux) \
	$(if $(call copied,gdb),$(GCC_LIBCS:%=build-gdb-%)) \
	$(if $(call copied,llvm),$(GCC_LIBCS:%=build-llvm-%)) \
	$(if $(call copied,qemu),build-qemu) \
	$(if $(call copied,spike),build-spike build-pk32 build-pk64) \
	$(if $(call copied,dejagnu),build-dejagnu)
# These sources are not needed. LLVM uses a header of binutils.
COPIED_SOURCES := \
	$(if $(call copied,llvm),LLVM $(if $(call copied,binutils),BINUTILS)) \
	$(if $(call copied,gcc),GCC) $(if $(call copied,gdb),GDB) \
	$(if $(call copied,libc),NEWLIB PICOLIBC GLIBC MUSL UCLIBC) \
	$(if $(call copied,qemu),QEMU) $(if $(call copied,spike),SPIKE PK) \
	$(if $(call copied,dejagnu),DEJAGNU)

all: $(patsubst %,stamps/build-%,$(filter qemu spike,$(COMPONENTS)))

# A testsuite needs the build directory of its component.
CHECKED_LIBCS := newlib newlib-nano linux
$(foreach c,$(filter binutils gcc gdb,$(COPIED_COMPONENTS)), \
	$(CHECKED_LIBCS:%=stamps/check-$(c)-%)): no-build-directory
ifneq ($(call copied,libc),)
$(GLIBC_BUILD_NAMES:%=stamps/check-glibc-linux-%): no-build-directory
endif
.PHONY: no-build-directory
no-build-directory:
	@echo "Only the tests of these components can run: $(COMPONENTS)" >&2; \
	exit 1
endif

# Print "<component> <C library> <build directory>" for each component that is
# built for the default target. Only for scripts, so keep the format.
BUILD_DIR_LIBC := $(DEFAULT_TARGET)
# Picolibc shares some of the tools of newlib.
BUILD_DIR_TOOLS := $(BUILD_DIR_LIBC:picolibc=newlib)
BUILD_DIRS_native := $(foreach c,$(COMPONENTS),$(c):build-$(c)-native)
BUILD_DIRS_cross = binutils:build-binutils-$(BUILD_DIR_TOOLS) \
	gcc:build-gcc-$(BUILD_DIR_LIBC)-stage2 \
	$(BUILD_DIRS_$(BUILD_DIR_LIBC):%=libc:%) \
	$(if $(filter yes,$(ENABLE_GDB)),gdb:build-gdb-$(BUILD_DIR_TOOLS)) \
	$(if $(filter yes,$(ENABLE_LLVM)),llvm:build-llvm-$(BUILD_DIR_LIBC))
BUILD_DIRS_newlib := build-newlib build-newlib-nano
BUILD_DIRS_picolibc := build-picolibc
BUILD_DIRS_linux := $(GLIBC_BUILD_NAMES:%=build-glibc-linux-%)
BUILD_DIRS_musl := build-musl-linux
BUILD_DIRS_uclibc := build-uclibc-linux
BUILD_DIRS := $(if $(filter native,$(BUILD_DIR_LIBC)),$(BUILD_DIRS_native), \
	$(filter-out $(foreach s,$(COPIED_STEPS),%:$(s)),$(BUILD_DIRS_cross)))
.PHONY: list-build-dirs
list-build-dirs:
	@$(foreach d,$(BUILD_DIRS),echo \
		"$(subst :, $(BUILD_DIR_LIBC) ,$(d))";):

# Build a component again in its build directories, after a change to its source,
# and install it. This does not run configure, or the steps that come later.
$(foreach c,binutils gcc libc gdb llvm, \
	$(eval REBUILD_$(c) := $(patsubst $(c):%,%,$(filter $(c):%,$(BUILD_DIRS)))))
REBUILD_libc += $(if $(filter build-newlib-nano,$(REBUILD_libc)),merge-newlib-nano)
REBUILD_qemu := $(filter-out $(COPIED_STEPS),build-qemu)
REBUILD_TARGETS := $(addprefix rebuild-,binutils gcc libc gdb llvm qemu)
.PHONY: $(REBUILD_TARGETS)
$(REBUILD_TARGETS): rebuild-%:
	@test -n "$(strip $(REBUILD_$*))" || \
		{ echo "This configuration does not build $*" >&2; exit 1; }
	+@set -e; for step in $(REBUILD_$*); do \
		$(RUN_STEP) --rebuild stamps/$$step; done

#
# Rule for auto init submodules
#

# <name>_SRC_GIT is the submodule to get, or empty for a source tree that is
# not inside this repository.
$(foreach v,GCC BINUTILS GDB NEWLIB PICOLIBC GLIBC MUSL UCLIBC QEMU SPIKE PK \
	LLVM DEJAGNU, \
	$(eval $(v)_SRC_GIT := \
	  $(if $(filter $(v),$(COPIED_SOURCES)),, \
	    $(if $(findstring $(srcdir),$($(v)_SRCDIR)),$($(v)_SRCDIR)/.git))))

ifneq ("$(wildcard $(GCC_SRCDIR)/.git)","")
GCCPKGVER := g$(shell git -C $(GCC_SRCDIR) describe --always --dirty --exclude '*')
else
GCCPKGVER :=
endif

$(srcdir)/%/.git:
	cd $(srcdir) && \
	flock `git rev-parse --git-dir`/config git submodule init $(dir $@) && \
	flock `git rev-parse --git-dir`/config git submodule update --progress --depth 1 $(dir $@)

#
# Steps that scripts/build-steps runs. The rules here only say what a step needs.
# The source directories come after a "|": they must exist, but a new date, such
# as after a git checkout, does not run the step again.
#



# The settings that scripts/build-steps gets, as RGT_<name>.
BUILD_VARS := MAKE srcdir builddir INSTALL_DIR SYSROOT INSTALL_TARGET CONFIGURE_HOST \
	NEWLIB_TUPLE PICOLIBC_TUPLE LINUX_TUPLE MUSL_TUPLE UCLIBC_TUPLE \
	NEWLIB_CC_FOR_TARGET GLIBC_CC_FOR_TARGET MUSL_CC_FOR_TARGET \
	UCLIBC_CC_FOR_TARGET \
	WITH_ABI WITH_ARCH WITH_TUNE WITH_ISA_SPEC WITH_GUILE WITH_SYSTEM_ZLIB \
	MULTILIB_FLAGS GLIBC_MULTILIB_NAMES GLIBC_BUILD_NAMES \
	CFLAGS_FOR_TARGET CXXFLAGS_FOR_TARGET \
	BINUTILS_SRCDIR BINUTILS_TARGET_FLAGS BINUTILS_NATIVE_FLAGS \
	GDB_SRCDIR GDB_TARGET_FLAGS GDB_NATIVE_FLAGS \
	GCC_SRCDIR gccsrcdir GCCPKGVER NEED_GCC_EXTERNAL_LIBRARIES \
	ENABLED_LANGUAGES ENABLE_DEFAULT_PIE ENABLE_LIBSANITIZER \
	GCC_CHECKING_FLAGS GCC_MULTILIB_FLAGS GCC_WITH_SPECS \
	HOST_STATIC_LIB_FLAGS GCC_EXTRA_CONFIGURE_FLAGS \
	QEMU_SRCDIR QEMU_TARGETS QEMU_EXTRA_CONFIGURE_FLAGS \
	SPIKE_SRCDIR PK_SRCDIR DEJAGNU_SRCDIR \
	LLVM_SRCDIR XLEN LLVM_GENERATOR LLVM_BUILD_TOOL \
	LLVM_PARALLEL_LINK_JOBS FLANG_PARALLEL_COMPILE_JOBS \
	LLVM_CC_FOR_TARGET LLVM_CXX_FOR_TARGET LLVM_CFLAGS_FOR_TARGET \
	LLVM_CXXFLAGS_FOR_TARGET LLVM_ASMFLAGS_FOR_TARGET \
	LLVM_EXTRA_CONFIGURE_FLAGS LLVM_OPENMP_EXTRA_CONFIGURE_FLAGS \
	NEWLIB_SRCDIR NEWLIB_TARGET_FLAGS PICOLIBC_SRCDIR \
	PICOLIBC_TARGET_FLAGS GLIBC_SRCDIR GLIBC_TARGET_FLAGS ENDIAN_POSTFIX \
	MUSL_SRCDIR MUSL_TARGET_FLAGS MUSL_CXX_FOR_TARGET UCLIBC_SRCDIR \
	LINUX_HEADERS_SRCDIR ASFLAGS_FOR_TARGET \
	BUILD_CC BUILD_CXX CMAKE MESON NINJA PYTHON3 \
	HOST_CC HOST_CXX HOST_AR HOST_NM HOST_RANLIB HOST_STRIP \
	HOST_TOOLCHAIN WITH_HOST_LIBS HOST_LIBS_DIR HOST_LIBS_SHARED_DIR FETCHER \
	NATIVE_AS NATIVE_LD ENABLE_BOOTSTRAP \
	PREBUILT_TOOLCHAIN COMPONENTS COPIED_STEPS TARGET_TUPLE
$(foreach v,$(BUILD_VARS),$(eval export RGT_$(v) = $$($(v))))

RUN_STEP = $(PYTHON3) $(srcdir)/scripts/build-steps/run.py
BUILD_STEP = $(RUN_STEP) $@

stamps/copy-prebuilt-toolchain: stamps/check-write-permission
	+$(BUILD_STEP)

stamps/build-linux-headers: $(PREPARATION_STAMP)
	+$(BUILD_STEP)

$(patsubst %,stamps/build-host-lib-%,$(HOST_LIBS) $(QEMU_HOST_LIBS)): \
		stamps/check-write-permission
	+$(BUILD_STEP)

stamps/build-host-lib-mpfr stamps/build-host-lib-isl: stamps/build-host-lib-gmp
stamps/build-host-lib-mpc: stamps/build-host-lib-mpfr
stamps/build-host-lib-glib: \
	$(addprefix stamps/build-host-lib-,zlib libffi pcre2)
stamps/build-host-lib-libslirp: stamps/build-host-lib-glib

# Check that the host programs only need the libraries of glibc. The build does
# this at its end, for what it installed.
CHECK_HOST_BINARIES = $(PYTHON3) $(srcdir)/scripts/check-host-binaries.py \
	$(if $(HOST_TOOLCHAIN),--glibc 2.17) $(CHECK_HOST_BINARIES_FLAGS) \
	$(INSTALL_DIR)
.PHONY: check-host-binaries
check-host-binaries:
	$(CHECK_HOST_BINARIES)

ifeq ($(WITH_HOST_LIBS),static)
$(GCC_LIBCS) $(filter native,$(DEFAULT_TARGET)) build-sim:
	$(CHECK_HOST_BINARIES) --newer stamps/check-write-permission
endif

# --enable-native: tools that run here and make programs for this machine. All
# that is not in COMPONENTS comes from the system.

.PHONY: native
ifeq ($(DEFAULT_TARGET),native)
native: $(COMPONENTS:%=stamps/build-%-native)

stamps/build-binutils-native: | $(BINUTILS_SRCDIR) $(BINUTILS_SRC_GIT)
stamps/build-gcc-native: \
		$(if $(filter binutils,$(COMPONENTS)),stamps/build-binutils-native) \
		| $(GCC_SRCDIR) $(GCC_SRC_GIT)
stamps/build-gdb-native: | $(GDB_SRCDIR) $(GDB_SRC_GIT)
$(COMPONENTS:%=stamps/build-%-native): $(PREPARATION_STAMP)
	+$(BUILD_STEP)

NATIVE_CHECKS := $(COMPONENTS:%=check-%-native)
.PHONY: check-native $(NATIVE_CHECKS)
check-native: $(filter $(REGRESSION_TEST_LIST:%=check-%-native),$(NATIVE_CHECKS))
$(NATIVE_CHECKS): %: stamps/%
$(NATIVE_CHECKS:%=stamps/%): stamps/check-%-native: stamps/build-%-native \
		$(DEJAGNU_STAMP)
	$(MAKE) -C build-$*-native $(NATIVE_CHECK_$*) \
		$(if $(RUNTESTFLAGS),"RUNTESTFLAGS=$(RUNTESTFLAGS)") || true
	date > $@
NATIVE_CHECK_binutils := -k check-binutils check-gas check-ld
NATIVE_CHECK_gcc := check-gcc
NATIVE_CHECK_gdb := -k check-gdb

ifneq (,$(filter gcc,$(COMPONENTS)))
.PHONY: check-smoke-native
check-smoke-native: stamps/build-gcc-native
	$(SMOKE) --libc=native --cc=$(INSTALL_DIR)/bin/gcc \
		--run="env LD_LIBRARY_PATH=$(INSTALL_DIR)/lib" --out=build-smoke-native
endif

NATIVE_REPORTS := $(COMPONENTS:%=report-%-native)
.PHONY: report-native $(NATIVE_REPORTS)
report-native: $(filter $(REGRESSION_TEST_LIST:%=report-%-native),$(NATIVE_REPORTS))
$(NATIVE_REPORTS): report-%-native: stamps/check-%-native
	$(srcdir)/scripts/testsuite/report.py $* glibc $(REPORT_DEFAULT_PIE) \
		$(patsubst --with-%,--%,$(WITH_ARCH) $(WITH_ABI)) \
		$(NATIVE_RESULTS_$*)
NATIVE_RESULTS_binutils := build-binutils-native
NATIVE_RESULTS_gcc := build-gcc-native/gcc/testsuite
NATIVE_RESULTS_gdb := build-gdb-native
else
native:
	@echo "Configure with --enable-native first" >&2; exit 1
endif

# Picolibc shares the bare-metal ELF target tuple with newlib, so its
# binutils and gdb builds are identical. Reuse the newlib ones instead
# of building the same tools twice.
stamps/build-binutils-picolibc: stamps/build-binutils-newlib
	mkdir -p $(dir $@) && touch $@

stamps/build-gdb-picolibc: stamps/build-gdb-newlib
	mkdir -p $(dir $@) && touch $@

$(addprefix stamps/build-binutils-,newlib linux musl uclibc linux-native): \
		$(PREPARATION_STAMP) | $(BINUTILS_SRCDIR) $(BINUTILS_SRC_GIT)
	+$(BUILD_STEP)

stamps/build-binutils-linux-native: stamps/build-gcc-linux-stage2

$(addprefix stamps/build-gdb-,newlib linux musl uclibc): \
		$(PREPARATION_STAMP) | $(GDB_SRCDIR) $(GDB_SRC_GIT)
	+$(BUILD_STEP)

# GCC is built twice: stage 1 builds the C library, and stage 2 is the final
# compiler, built with that library.
$(GCC_LIBCS:%=stamps/build-gcc-%-stage1): stamps/build-gcc-%-stage1: \
		stamps/build-binutils-% | $(GCC_SRCDIR) $(GCC_SRC_GIT)
	+$(BUILD_STEP)

$(patsubst %,stamps/build-gcc-%-stage1,linux musl uclibc): \
		stamps/build-linux-headers

stamps/build-newlib stamps/build-newlib-nano: \
		stamps/build-gcc-newlib-stage1 \
		| $(NEWLIB_SRCDIR) $(NEWLIB_SRC_GIT)
	+$(BUILD_STEP)

stamps/merge-newlib-nano: stamps/build-newlib-nano stamps/build-newlib
	+$(BUILD_STEP)

stamps/build-picolibc: stamps/build-gcc-picolibc-stage1 \
		| $(PICOLIBC_SRCDIR) $(PICOLIBC_SRC_GIT)
	+$(BUILD_STEP)

stamps/build-glibc-linux-headers \
$(addprefix stamps/build-glibc-linux-,$(GLIBC_BUILD_NAMES)): \
		stamps/build-gcc-linux-stage1 | $(GLIBC_SRCDIR) $(GLIBC_SRC_GIT)
	+$(BUILD_STEP)

stamps/build-musl-linux stamps/build-musl-linux-headers: \
		stamps/build-gcc-musl-stage1 | $(MUSL_SRCDIR) $(MUSL_SRC_GIT)
	+$(BUILD_STEP)

stamps/build-uclibc-linux: stamps/build-gcc-uclibc-stage1 \
		| $(UCLIBC_SRCDIR) $(UCLIBC_SRC_GIT)
	+$(BUILD_STEP)

$(GCC_LIBCS:%=stamps/build-gcc-%-stage2): | $(GCC_SRCDIR) $(GCC_SRC_GIT)
	+$(BUILD_STEP)

stamps/build-gcc-newlib-stage2: stamps/build-newlib stamps/merge-newlib-nano
stamps/build-gcc-picolibc-stage2: stamps/build-picolibc
stamps/build-gcc-linux-stage2: stamps/build-glibc-linux-headers \
		$(addprefix stamps/build-glibc-linux-,$(GLIBC_BUILD_NAMES))
stamps/build-gcc-musl-stage2: stamps/build-musl-linux \
		stamps/build-musl-linux-headers
stamps/build-gcc-uclibc-stage2: stamps/build-uclibc-linux

stamps/build-gcc-linux-native: \
		stamps/build-gcc-linux-stage2 stamps/build-binutils-linux-native \
		| $(GCC_SRCDIR) $(GCC_SRC_GIT)
	+$(BUILD_STEP)

stamps/install-host-gcc: | $(GCC_SRCDIR) $(GCC_SRC_GIT)
	+$(BUILD_STEP)

# LLVM uses the C library, libgcc and the binutils that are built with GCC.
LLVM_LIBCS := newlib linux musl
$(LLVM_LIBCS:%=stamps/build-llvm-%): stamps/build-llvm-%: \
		stamps/build-gcc-%-stage2 \
		| $(LLVM_SRCDIR) $(LLVM_SRC_GIT) $(BINUTILS_SRCDIR) $(BINUTILS_SRC_GIT)
	+$(BUILD_STEP)

stamps/build-qemu: $(QEMU_HOST_LIBS:%=stamps/build-host-lib-%)
stamps/build-qemu: $(PREPARATION_STAMP) | $(QEMU_SRCDIR) $(QEMU_SRC_GIT)
	+$(BUILD_STEP)

stamps/build-spike: $(PREPARATION_STAMP) | $(SPIKE_SRCDIR) $(SPIKE_SRC_GIT)
	+$(BUILD_STEP)

stamps/build-pk32 stamps/build-pk64: \
		stamps/build-gcc-newlib-stage2 | $(PK_SRCDIR) $(PK_SRC_GIT)
	+$(BUILD_STEP)

stamps/build-dejagnu: $(PREPARATION_STAMP) \
		| $(DEJAGNU_SRCDIR) $(DEJAGNU_SRC_GIT)
	+$(BUILD_STEP)

# Build and run a few small programs with the installed toolchain.
check-smoke-newlib: SMOKE_TUPLE := $(NEWLIB_TUPLE)
check-smoke-linux: SMOKE_TUPLE := $(LINUX_TUPLE)
check-smoke-musl: SMOKE_TUPLE := $(MUSL_TUPLE)
check-smoke-uclibc: SMOKE_TUPLE := $(UCLIBC_TUPLE)
check-smoke-picolibc: SMOKE_TUPLE := $(PICOLIBC_TUPLE)
check-smoke-newlib: stamps/merge-newlib-nano
# The picolibc programs are only built.
$(filter-out %-picolibc,$(SMOKE_TARGETS)): $(SIM_STAMP)
$(SMOKE_TARGETS): check-smoke-%: stamps/build-gcc-%-stage2
	$(SIM_PREPARE) $(SMOKE) --libc=$* \
		--cc=$(INSTALL_DIR)/bin/$(SMOKE_TUPLE)-gcc \
		--run="$(SMOKE_RUN)" --out=build-smoke-$*

stamps/check-gcc-newlib: stamps/build-gcc-newlib-stage2 $(SIM_STAMP) $(DEJAGNU_STAMP)
	$(SIM_PREPARE) $(MAKE) -C build-gcc-newlib-stage2 check-gcc "RUNTESTFLAGS=$(RUNTESTFLAGS) --target_board='$(NEWLIB_TARGET_BOARDS)'"
	mkdir -p $(dir $@)
	date > $@

stamps/check-gcc-newlib-nano: stamps/build-gcc-newlib-stage2 $(SIM_STAMP) $(DEJAGNU_STAMP)
	$(SIM_PREPARE) $(MAKE) -C build-gcc-newlib-stage2 check-gcc "RUNTESTFLAGS=$(RUNTESTFLAGS) --target_board='$(NEWLIB_NANO_TARGET_BOARDS)'"
	mkdir -p $(dir $@)
	date > $@

stamps/check-gcc-linux: stamps/build-gcc-linux-stage2 $(SIM_STAMP) $(DEJAGNU_STAMP)
	$(SIM_PREPARE) $(MAKE) -C build-gcc-linux-stage2 check-gcc "RUNTESTFLAGS=$(RUNTESTFLAGS) --target_board='$(GLIBC_TARGET_BOARDS)'"
	mkdir -p $(dir $@)
	date > $@

stamps/check-glibc-linux-%: stamps/build-gcc-linux-stage2 $(SIM_STAMP) $(DEJAGNU_STAMP) \
		$(addprefix stamps/build-glibc-linux-,$(GLIBC_BUILD_NAMES))
	$(eval $@_BUILD_DIR := $(notdir $@))
	$(eval $@_BUILD_DIR := $(subst check-,build-,$($@_BUILD_DIR)))
	$(SIM_PREPARE) $(MAKE) -C $($@_BUILD_DIR) check
	mkdir -p $(dir $@)
	date > $@

.PHONY: check-dhrystone-newlib check-dhrystone-newlib-nano
check-dhrystone-newlib: $(patsubst %,stamps/check-dhrystone-newlib-%,$(NEWLIB_MULTILIB_NAMES))
check-dhrystone-newlib-nano: $(patsubst %,stamps/check-dhrystone-newlib-nano-%,$(NEWLIB_MULTILIB_NAMES))

stamps/check-dhrystone-newlib-%: \
		stamps/build-gcc-newlib-stage2 \
		$(SIM_STAMP) \
		$(wildcard $(srcdir)/test/benchmarks/dhrystone/*)
	$(eval $@_ARCH := $(word 4,$(subst -, ,$@)))
	$(eval $@_ABI := $(word 5,$(subst -, ,$@)))
	$(eval $@_XLEN := $(call arch_xlen,$($@_ARCH)))
	$(SIM_PREPARE) $(srcdir)/test/benchmarks/dhrystone/check -march=$($@_ARCH) -mabi=$($@_ABI) -cc=riscv$(XLEN)-unknown-elf-gcc -objdump=riscv$(XLEN)-unknown-elf-objdump -sim=riscv$($@_XLEN)-unknown-elf-run -out=$@ $(filter %.c,$^) || true

stamps/check-dhrystone-newlib-nano-%: \
		stamps/build-gcc-newlib-stage2 \
		$(SIM_STAMP) \
		$(wildcard $(srcdir)/test/benchmarks/dhrystone/*)
	$(eval $@_ARCH := $(word 5,$(subst -, ,$@)))
	$(eval $@_ABI := $(word 6,$(subst -, ,$@)))
	$(eval $@_XLEN := $(call arch_xlen,$($@_ARCH)))
	$(SIM_PREPARE) $(srcdir)/test/benchmarks/dhrystone/check -march=$($@_ARCH) -mabi=$($@_ABI) -specs=nano.specs -cc=riscv$(XLEN)-unknown-elf-gcc -objdump=riscv$(XLEN)-unknown-elf-objdump -sim=riscv$($@_XLEN)-unknown-elf-run -out=$@ $(filter %.c,$^) || true

.PHONY: check-dhrystone-linux
check-dhrystone-linux: $(patsubst %,stamps/check-dhrystone-linux-%,$(GLIBC_MULTILIB_NAMES))

stamps/check-dhrystone-linux-%: \
		stamps/build-gcc-linux-stage2 \
		$(SIM_STAMP) \
		$(wildcard $(srcdir)/test/benchmarks/dhrystone/*)
	$(eval $@_ARCH := $(word 4,$(subst -, ,$@)))
	$(eval $@_ABI := $(word 5,$(subst -, ,$@)))
	$(eval $@_XLEN := $(call arch_xlen,$($@_ARCH)))
	$(SIM_PREPARE) $(srcdir)/test/benchmarks/dhrystone/check -march=$($@_ARCH) -mabi=$($@_ABI) -cc=riscv$(XLEN)-unknown-elf-gcc -objdump=riscv$(XLEN)-unknown-elf-objdump -sim=riscv$($@_XLEN)-unknown-elf-run -out=$@ $(filter %.c,$^) || true

stamps/check-binutils-newlib: stamps/build-gcc-newlib-stage2 $(SIM_STAMP) $(DEJAGNU_STAMP)
	$(SIM_PREPARE) $(MAKE) -C build-binutils-newlib check-binutils check-gas check-ld -k "RUNTESTFLAGS=--target_board='$(call with_fallback_arch,$(NEWLIB_TARGET_BOARDS))'" || true
	date > $@

stamps/check-binutils-newlib-nano: stamps/build-gcc-newlib-stage2 $(SIM_STAMP) $(DEJAGNU_STAMP)
	$(SIM_PREPARE) $(MAKE) -C build-binutils-newlib check-binutils check-gas check-ld -k "RUNTESTFLAGS=--target_board='$(call with_fallback_arch,$(NEWLIB_NANO_TARGET_BOARDS))'" || true
	date > $@

stamps/check-binutils-linux: stamps/build-gcc-linux-stage2 $(SIM_STAMP) $(DEJAGNU_STAMP)
	$(SIM_PREPARE) $(MAKE) -C build-binutils-linux check-binutils check-gas check-ld -k "RUNTESTFLAGS=--target_board='$(call with_fallback_arch,$(GLIBC_TARGET_BOARDS))'" || true
	date > $@

stamps/check-gdb-newlib: stamps/build-gcc-newlib-stage2 stamps/build-gdb-newlib $(SIM_STAMP) $(DEJAGNU_STAMP)
	$(SIM_PREPARE) $(MAKE) -C build-gdb-newlib check-gdb -k "RUNTESTFLAGS=--target_board='$(NEWLIB_TARGET_BOARDS)'" || true
	date > $@

stamps/check-gdb-newlib-nano: stamps/build-gcc-newlib-stage2 stamps/build-gdb-newlib $(SIM_STAMP) $(DEJAGNU_STAMP)
	$(SIM_PREPARE) $(MAKE) -C build-gdb-newlib check-gdb -k "RUNTESTFLAGS=--target_board='$(NEWLIB_NANO_TARGET_BOARDS)'" || true
	date > $@

stamps/check-gdb-linux: stamps/build-gcc-linux-stage2 stamps/build-gdb-linux $(SIM_STAMP) $(DEJAGNU_STAMP)
	$(SIM_PREPARE) $(MAKE) -C build-gdb-linux check-gdb -k "RUNTESTFLAGS=--target_board='$(GLIBC_TARGET_BOARDS)'" || true
	date > $@

.PHONY: report-gcc-newlib report-gcc-newlib-nano
report-gcc-newlib: stamps/check-gcc-newlib
	$(srcdir)/scripts/testsuite/report.py gcc newlib build-gcc-newlib-stage2/gcc/testsuite

report-gcc-newlib-nano: stamps/check-gcc-newlib-nano
	$(srcdir)/scripts/testsuite/report.py gcc newlib-nano build-gcc-newlib-stage2/gcc/testsuite

.PHONY: report-gcc-linux
report-gcc-linux: stamps/check-gcc-linux
	$(srcdir)/scripts/testsuite/report.py gcc glibc $(REPORT_DEFAULT_PIE) build-gcc-linux-stage2/gcc/testsuite

.PHONY: report-dhrystone-newlib report-dhrystone-newlib-nano
report-dhrystone-newlib: $(patsubst %,stamps/check-dhrystone-newlib-%,$(NEWLIB_MULTILIB_NAMES))
	if cat $^ | grep -v '^PASS'; then false; else true; fi
report-dhrystone-newlib-nano: $(patsubst %,stamps/check-dhrystone-newlib-nano-%,$(NEWLIB_MULTILIB_NAMES))
	if cat $^ | grep -v '^PASS'; then false; else true; fi

.PHONY: report-dhrystone-linux
report-dhrystone-linux: $(patsubst %,stamps/check-dhrystone-linux-%,$(GLIBC_MULTILIB_NAMES))
	if cat $^ | grep -v '^PASS'; then false; else true; fi

.PHONY: report-binutils-newlib report-binutils-newlib-nano
report-binutils-newlib: stamps/check-binutils-newlib
	$(srcdir)/scripts/testsuite/report.py binutils newlib build-binutils-newlib

report-binutils-newlib-nano: stamps/check-binutils-newlib-nano
	$(srcdir)/scripts/testsuite/report.py binutils newlib-nano build-binutils-newlib

.PHONY: report-binutils-linux
report-binutils-linux: stamps/check-binutils-linux
	$(srcdir)/scripts/testsuite/report.py binutils glibc $(REPORT_DEFAULT_PIE) build-binutils-linux

clean:
	rm -rf build-* install-* stamps

.PHONY: report-gdb-newlib report-gdb-newlib-nano
report-gdb-newlib: stamps/check-gdb-newlib
	$(srcdir)/scripts/testsuite/report.py gdb newlib build-gdb-newlib

report-gdb-newlib-nano: stamps/check-gdb-newlib-nano
	$(srcdir)/scripts/testsuite/report.py gdb newlib-nano build-gdb-newlib

.PHONY: report-gdb-linux
report-gdb-linux: stamps/check-gdb-linux
	$(srcdir)/scripts/testsuite/report.py gdb glibc $(REPORT_DEFAULT_PIE) build-gdb-linux

distclean: clean

# All of the packages install themselves, so our install target does nothing.
install:

# Configure again when configure changed, with the command in the second line
# of config.mk. make then reads config.mk again.
config.mk: $(srcdir)/configure $(wildcard $(srcdir)/scripts/configure/*.py)
	cd $(builddir) && eval "$$(sed -n '2s/^# //p' config.mk)"
