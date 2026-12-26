## Process this file with autoconf 2.71. Other versions may not work.
AC_INIT([riscv-toolchain],[1.0])

# This must come before all other checks, which then find these tools.
AC_ARG_WITH(host-toolchain,
	[AS_HELP_STRING([--with-host-toolchain=pixi],
		[Get the host compiler and the build tools with pixi, instead of
		 using the ones of the host. The toolchain then runs on any
		 Linux with glibc 2.17 or later. @<:@--without-host-toolchain@:>@])],
	[],
	[with_host_toolchain=no]
	)

AC_ARG_WITH(host-libs-dir,
	[AS_HELP_STRING([--with-host-libs-dir=DIR],
		[Keep the libraries of --with-host-libs=static and their
		 downloads in DIR, to share them with other build directories.
		 @<:@the build directory@:>@])])
AS_CASE([$with_host_libs_dir],
	[no], [with_host_libs_dir=],
	[yes], [AC_MSG_ERROR([--with-host-libs-dir needs a directory])])
AS_IF([test "x$with_host_libs_dir" != x],
	[host_libs_shared_dir=`mkdir -p "$with_host_libs_dir" && cd "$with_host_libs_dir" && pwd -P`
	 AS_IF([test "x$host_libs_shared_dir" = x],
		[AC_MSG_ERROR([cannot use $with_host_libs_dir])])],
	[host_libs_shared_dir=])
AC_SUBST(host_libs_shared_dir)

# Set host_libs_dir. A shared directory has one subdirectory for each host
# compiler and each version of the build scripts: $1 tells the compilers apart.
set_host_libs_dir() {
	host_libs_dir=`pwd`/install-host-libs
	if test "x$host_libs_shared_dir" != x; then
		host_libs_key=`{ echo "$1"; uname -m; cat "$srcdir/scripts/build-steps/host_libs.py" "$srcdir/scripts/host-libs/wrap.sh"; } | cksum | tr ' ' -`
		host_libs_dir=$host_libs_shared_dir/$host_libs_key
	fi
}

host_toolchain=
host_toolchain_path=
AS_CASE([$with_host_toolchain],
	[no], [],
	[pixi],
	[host_toolchain=pixi
	 set_host_libs_dir "pixi `cksum < "$srcdir/scripts/host-toolchain/pixi.lock"`"
	 host_toolchain_dir=`pwd`/host-toolchain
	 AC_MSG_NOTICE([installing the host toolchain in $host_toolchain_dir])
	 "$srcdir/scripts/host-toolchain/setup.sh" "$host_toolchain_dir" "$host_libs_dir" ||
	   AC_MSG_ERROR([could not install the host toolchain])
	 host_toolchain_path=$host_toolchain_dir/pkg-config:$host_toolchain_dir/bin:$host_toolchain_dir/.pixi/envs/tools/bin
	 PATH=$host_toolchain_path:$PATH
	 export PATH
	 dnl Settings for another compiler do not fit this one.
	 unset AR CC CFLAGS CPPFLAGS CXX CXXFLAGS LDFLAGS LIBS NM RANLIB STRIP],
	[AC_MSG_ERROR([unknown host toolchain: $with_host_toolchain])])
AC_SUBST(host_toolchain)
AC_SUBST(host_toolchain_path)

AC_PROG_CC
AC_PROG_CXX
AC_PROG_FGREP
AC_PROG_GREP
AC_CHECK_PROGS([AR], [ar])
AC_CHECK_PROGS([NM], [nm])
AC_CHECK_PROGS([RANLIB], [ranlib])
AC_CHECK_PROGS([STRIP], [strip])
AC_CHECK_PROGS([CMAKE], [cmake], [cmake])
AC_CHECK_PROGS([MESON], [meson], [meson])
AC_CHECK_PROGS([NINJA], [ninja], [ninja])
AC_CHECK_PROGS([PYTHON3], [python3], [python3])

# Print a command with absolute paths. It can have more than one program, such
# as "ccache gcc".
absolute_command () {
  absolute=
  for word in $[]1; do
    AS_CASE([$word],
      [-* | /* | ?:[[\\/]]*], [],
      [*/*], [word=`pwd`/$word],
      [path=`command -v "$word" 2>/dev/null`
       AS_CASE([$path], [/*], [word=$path])])
    absolute="$absolute$word "
  done
  echo "$absolute" | sed 's/ *$//'
}

# The build uses the programs that are found here, whatever PATH is later.
m4_foreach_w([tool], [CC CXX AR NM RANLIB STRIP CMAKE MESON NINJA PYTHON3],
  [tool=`absolute_command "$tool"`
AC_MSG_NOTICE([using tool=$tool])
])

AC_PATH_PROG([BASH], [bash],
	[AC_MSG_ERROR([bash not found])])

AC_PATH_PROGS_FEATURE_CHECK([GAWK], [gawk awk],
	[AS_IF([$ac_path_GAWK --version 2>&1 | $FGREP GNU >/dev/null],
		[ac_cv_path_GAWK=$ac_path_GAWK ac_path_GAWK_found=:])],
	[AC_MSG_ERROR([GNU Awk not found])])
AC_SUBST([GAWK], [$ac_cv_path_GAWK])

AC_PATH_PROGS_FEATURE_CHECK([GSED], [gsed sed],
	[AS_IF([$ac_path_GSED --version 2>&1 | $FGREP GNU >/dev/null],
		[ac_cv_path_GSED=$ac_path_GSED ac_path_GSED_found=:])],
	[AC_MSG_ERROR([GNU sed not found])])
AC_SUBST([GSED], [$ac_cv_path_GSED])

need_gcc_external_libraries="no"
AC_CHECK_LIB(gmp, __gmpz_init, ,
	[need_gcc_external_libraries="yes"])
AC_CHECK_LIB(mpfr, mpfr_init, ,
	[need_gcc_external_libraries="yes"])
AC_CHECK_LIB(mpc, mpc_init2, ,
	[need_gcc_external_libraries="yes"])
AS_IF([test x"$need_gcc_external_libraries" != xno],
	[AC_SUBST(NEED_GCC_EXTERNAL_LIBRARIES,true)],
	[AC_SUBST(NEED_GCC_EXTERNAL_LIBRARIES,false)])

AC_PATH_PROG([CURL], [curl], [no])
AC_PATH_PROG([WGET], [wget], [no])
AC_PATH_PROG([FTP], [ftp], [no])
AS_IF([test x"$CURL" != xno], [FETCHER="$CURL -L -o - --ftp-pasv --retry 10"],
	[test x"$WGET" != xno], [FETCHER="$WGET -O -"],
	[test x"$FTP" != xno], [FETCHER="$FTP -o - -p"],
	[AC_MSG_ERROR([no file transfer utility found])])
AC_SUBST(FETCHER)

AC_ARG_ENABLE(newlib,
	[AS_HELP_STRING([--enable-newlib],
		[set newlib as the default make target @<:@--disable-newlib@:>@])])

AC_ARG_ENABLE(linux,
	[AS_HELP_STRING([--enable-linux],
		[set linux as the default make target @<:@--disable-linux@:>@])])

AC_ARG_ENABLE(musl,
	[AS_HELP_STRING([--enable-musl],
		[set musl as the default make target @<:@--disable-musl@:>@])])

AC_ARG_ENABLE(uclibc,
	[AS_HELP_STRING([--enable-uclibc],
		[set uclibc as the default make target @<:@--disable-uclibc@:>@])])

AC_ARG_ENABLE(picolibc,
	[AS_HELP_STRING([--enable-picolibc],
		[set picolibc as the default make target @<:@--disable-picolibc@:>@])])

AC_ARG_ENABLE(native,
	[AS_HELP_STRING([--enable-native],
		[build tools that run on this RISC-V Linux machine and make programs
		 for it. They use its C library, and also everything else that
		 --with-components does not list @<:@--disable-native@:>@])])

AS_IF([test "x$enable_native" = xyes],
	[AC_SUBST(default_target, native)],
	[test "x$enable_linux" = xyes],
	[AC_SUBST(default_target, linux)],
	[test "x$enable_musl" = xyes],
	[AC_SUBST(default_target, musl)],
	[test "x$enable_uclibc" = xyes],
	[AC_SUBST(default_target, uclibc)],
	[test "x$enable_picolibc" = xyes],
	[AC_SUBST(default_target, picolibc)],
	[test "x$enable_newlib" = xyes],
	[AC_SUBST(default_target, newlib)],
	[AC_SUBST(default_target, newlib)])

AC_ARG_WITH(prebuilt-toolchain,
	[AS_HELP_STRING([--with-prebuilt-toolchain=DIR],
		[Copy the toolchain in DIR to the prefix, and build only what
		 --with-components lists. Options such as --with-arch default to
		 those of the prebuilt GCC])],
	[],
	[with_prebuilt_toolchain=no]
	)
AC_ARG_WITH(components,
	[AS_HELP_STRING([--with-components=LIST],
		[What to build over the prebuilt toolchain, or with
		 --enable-native, such as gcc or binutils,gcc. LIST can have
		 binutils, gcc, libc, gdb, llvm, qemu and spike. Only the first
		 two and gdb work with --enable-native, and are its default])],
	[],
	[with_components=no]
	)

# For the settings of another GCC. What is built must fit to the rest, so it
# uses the same ones.
configured_with () {
  echo "$gcc_settings" | sed -n "s/^Configured with:.* '*--$[]1=\\([[^ ']]*\\).*/\\1/p"
}
# default_to <variable> <value>: for an option that is not given.
default_to () {
  eval "test \"x\$$[]1\" != x" || test "x$[]2" = x || eval "$[]1=\$[]2"
}

prebuilt_toolchain=
components=
native_as=
native_ld=
AS_IF([test "x$enable_native" = xyes],
	[AS_IF([test "x$with_prebuilt_toolchain" != xno],
		[AC_MSG_ERROR([--enable-native does not work with --with-prebuilt-toolchain])])
	 AS_IF([test "x${with_host-default}" != xdefault || test "x$enable_multilib" = xyes || test "x${with_multilib_generator-no}" != xno || test "x$enable_llvm" = xyes],
		[AC_MSG_ERROR([--enable-native does not work with --with-host, multilib or --enable-llvm])])
	 AS_CASE([`$CC -dumpmachine`],
		[riscv*-linux*], [],
		[AC_MSG_ERROR([--enable-native needs a RISC-V Linux machine])])
	 AS_IF([test "x$with_components" = xno],
		[components="binutils gcc"
		 AS_IF([test "x$enable_gdb" != xno], [components="$components gdb"])],
		[components=`echo "$with_components" | tr , ' '`])
	 for component in $components; do
	   AS_CASE([$component],
		[binutils | gcc | gdb], [],
		[AC_MSG_ERROR([--enable-native cannot build this component: $component])])
	 done

	 dnl Not every host compiler is GCC.
	 gcc_settings=`$CC -v 2>&1`
	 AS_IF([test "x`configured_with with-arch`" = x], [gcc_settings=`gcc -v 2>&1`])
	 AS_IF([test "x$with_arch" = x],
		[default_to with_arch "`configured_with with-arch`"
		 default_to with_abi "`configured_with with-abi`"])
	 AS_CASE([$gcc_settings],
		[*--enable-default-pie*], [default_to enable_default_pie yes])

	 AS_CASE([" $components "],
		[*" binutils "*], [],
		[native_as=`command -v as`
		 native_ld=`command -v ld`
		 AS_IF([test "x$native_as" = x || test "x$native_ld" = x],
			[AC_MSG_ERROR([this machine has no as or ld: add binutils to --with-components])])])
	 AC_MSG_NOTICE([building $components for this machine (arch: ${with_arch-default}, abi: ${with_abi-default}, as: ${native_as:-new}, ld: ${native_ld:-new})])],
	[test "x$with_prebuilt_toolchain" = xno],
	[AS_IF([test "x$with_components" != xno],
		[AC_MSG_ERROR([--with-components needs --with-prebuilt-toolchain or --enable-native])])],
	[prebuilt_toolchain=`cd "$with_prebuilt_toolchain" 2>/dev/null && pwd -P`
	 AS_IF([test "x$prebuilt_toolchain" = x],
		[AC_MSG_ERROR([not a directory: $with_prebuilt_toolchain])])
	 real_prefix=`cd "$prefix" 2>/dev/null && pwd -P || echo "$prefix"`
	 AS_CASE([$real_prefix/],
		[$prebuilt_toolchain/*], [AC_MSG_ERROR([--prefix must be outside the prebuilt toolchain])])

	 components=`echo "$with_components" | tr , ' '`
	 dnl To ask for LLVM is to ask to build it.
	 AS_CASE([" $components "],
		[*" llvm "*], [enable_llvm=yes],
		[AS_IF([test "x$enable_llvm" = xyes], [components="$components llvm"])])
	 AS_CASE([" $components "], [*" gdb "*], [enable_gdb=yes])
	 for component in $components; do
	   AS_CASE([$component],
		[binutils | gcc | libc | gdb | llvm | qemu | spike], [],
		[no | yes], [AC_MSG_ERROR([--with-prebuilt-toolchain needs --with-components])],
		[AC_MSG_ERROR([unknown component: $component])])
	 done

	 AS_CASE([$default_target],
		[linux], [prebuilt_os=linux-gnu],
		[musl | uclibc], [prebuilt_os=linux-$default_target],
		[prebuilt_os=elf])
	 AS_CASE([$with_arch],
		[*rv32*], [prebuilt_cpu=riscv32],
		[?*], [prebuilt_cpu=riscv64],
		[prebuilt_cpu='riscv[[36]][[24]]'])
	 AS_IF([test "x$with_endian" = xbig], [prebuilt_cpu=${prebuilt_cpu}be])
	 set dummy "$prebuilt_toolchain"/bin/$prebuilt_cpu-unknown-$prebuilt_os-gcc
	 AS_IF([test $[]# -gt 2],
		[AC_MSG_ERROR([the prebuilt toolchain has more than one GCC: use --with-arch])])
	 gcc_settings=`"$[]2" -v 2>&1` ||
	   AC_MSG_ERROR([the prebuilt toolchain has no GCC that runs here: $[]2])

	 prebuilt_abi=`configured_with with-abi`
	 AS_IF([test "x$with_arch" = x],
		[default_to with_arch "`configured_with with-arch`"
		 default_to with_abi "$prebuilt_abi"])
	 default_to with_tune "`configured_with with-tune`"
	 default_to with_isa_spec "`configured_with with-isa-spec`"
	 default_to with_cmodel "`echo "$gcc_settings" |
	   sed -n 's/^Configured with:.*:-mcmodel=\([[a-z]]*\)}.*/\1/p'`"
	 AS_IF([test "x$enable_multilib$with_multilib_generator" = x],
		[default_to with_multilib_generator "`configured_with with-multilib-generator`"
		 AS_CASE([$with_multilib_generator/$gcc_settings],
			[/*--enable-multilib*], [enable_multilib=yes])])
	 AS_CASE([$gcc_settings],
		[*--enable-default-pie*], [default_to enable_default_pie yes])
	 AC_MSG_NOTICE([building $components over $prebuilt_toolchain (arch: ${with_arch-default}, abi: ${with_abi-default})])])
AC_SUBST(prebuilt_toolchain)
AC_SUBST(components)
AC_SUBST(native_as)
AC_SUBST(native_ld)

AC_ARG_ENABLE(bootstrap,
	[AS_HELP_STRING([--enable-bootstrap],
		[with --enable-native, build GCC with itself @<:@--disable-bootstrap@:>@])])
AS_IF([test "x$enable_bootstrap" = xyes],
	[AS_IF([test "x$enable_native" != xyes],
		[AC_MSG_ERROR([--enable-bootstrap needs --enable-native])])
	 AC_SUBST(enable_bootstrap, --enable-bootstrap)],
	[AC_SUBST(enable_bootstrap, --disable-bootstrap)])

AC_ARG_ENABLE(debug_info,
	[AS_HELP_STRING([--enable-debug-info],
		[build glibc/musl/newlibc/libgcc with debug information])])

AS_IF([test "x$enable_debug_info" = xyes],
	[AC_SUBST(debug_info, "-g")],
	[AC_SUBST(debug_info, "")])

AC_ARG_ENABLE(default-pie,
	[AS_HELP_STRING([--enable-default-pie],
		[build linux toolchain with default PIE @<:@--enable-default-pie@:>@])])

AS_IF([test "x$enable_default_pie" = xyes],
	[AC_SUBST(enable_default_pie, "--enable-default-pie")],
	[AC_SUBST(enable_default_pie, "--disable-default-pie")])

AC_ARG_ENABLE(host-static-libs,
	[AS_HELP_STRING([--enable-host-static-libs],
		[link the host GMP/MPFR/MPC/ISL libraries statically into the
		 host GCC binaries (default off)])])

dnl Each library needs a matching --with-<name>-lib in the GCC configure.
host_static_lib_list="gmp mpfr mpc isl"

dnl Symlinks live in a .a-only directory, so -L picks the archive even where
dnl the .so is installed too; gcc-flags.mk carries the resulting flags.
host_static_libs=no
host_static_lib_dir=
AC_SUBST(host_static_libs)
AC_SUBST(host_static_lib_dir)

AS_IF([test "x$enable_host_static_libs" = xyes],
	[host_static_libs=yes
	 host_static_lib_dir=`pwd`/host-static-libs
	 rm -rf host-static-libs
	 mkdir -p host-static-libs
	 : > host-static-libs/gcc-flags.mk
	 AC_MSG_CHECKING([for host static libraries])
	 found_libs=""
	 for lib in $host_static_lib_list; do
	   libpath=`$CC --print-file-name=lib${lib}.a 2>/dev/null || echo ""`
	   case "$libpath" in
	     /*)
	       ln -sf "$libpath" host-static-libs/lib${lib}.a
	       echo "HOST_STATIC_LIB_FLAGS += --with-${lib}-lib=$host_static_lib_dir" >> host-static-libs/gcc-flags.mk
	       found_libs="$found_libs $lib"
	       ;;
	     *)
	       AC_MSG_WARN([lib${lib}.a not found, ${lib} will be linked dynamically])
	       ;;
	   esac
	 done
	 AC_MSG_RESULT([$found_libs])])

AC_ARG_WITH(arch,
	[AS_HELP_STRING([--with-arch=rv64gc],
		[Sets the base RISC-V ISA, defaults to rv64gc])],
	[],
	[with_arch=rv64gc]
	)

AC_ARG_WITH(abi,
	[AS_HELP_STRING([--with-abi=lp64d],
		[Sets the base RISC-V ABI, defaults to lp64d])],
	[],
	[with_abi=default]
	)

AC_ARG_WITH(tune,
	[AS_HELP_STRING([--with-tune=generic],
		[Set the base RISC-V CPU, defaults to GCC's default])],
	[],
	[with_tune=no]
	)

AS_IF([test "x$with_tune" != xno],
	[AC_SUBST(WITH_TUNE,--with-tune=$with_tune)],
	[AC_SUBST(WITH_TUNE,"")])

AC_ARG_WITH(isa-spec,
	[AS_HELP_STRING([--with-isa-spec=20191213],
		[Set the default ISA spec version, default to 20191213, available options: 2.2, 20190608, 20191213])],
	[],
	[with_isa_spec=20191213]
	)

AC_ARG_WITH(sim,
	[AS_HELP_STRING([--with-sim=qemu],
		[Sets the base RISC-V Simulator, defaults to qemu])],
	[],
	[with_sim=qemu]
	)

AC_ARG_WITH(languages,
	[AS_HELP_STRING([--with-languages=],
		[Sets the enabled languages for GNU toolchain, defaults to c,c++,fortran for Linux/native and Linux/glibc or c,c++ for Bare-metal (Newlib and Picolibc), Linux/musl and Linux/uClibc])],
	[]
	) 

AS_IF([test "x$with_abi" = xdefault],
	[AS_CASE([$with_arch],
		[*rv64g* | *rv64*d*], [with_abi=lp64d],
		[*rv64*f*], [with_abi=lp64f],
		[*rv64*], [with_abi=lp64],
		[*rv32e*], [with_abi=ilp32e],
		[*rv32g* | *rv32*d*], [with_abi=ilp32d],
		[*rv32*f*], [with_abi=ilp32f],
		[*rv32*], [with_abi=ilp32],
		[AC_MSG_ERROR([Unknown arch])]
	)])

AS_IF([test "x$prebuilt_abi" != x && test "x$prebuilt_abi" != "x$with_abi" && test "x$enable_multilib" != xyes && test "x${with_multilib_generator-no}" = xno],
	[AC_MSG_ERROR([the prebuilt toolchain uses the ABI $prebuilt_abi, not $with_abi])])

AC_SUBST(WITH_ARCH, --with-arch=$with_arch)
AC_SUBST(WITH_ABI, --with-abi=$with_abi)
AC_SUBST(WITH_ISA_SPEC, --with-isa-spec=$with_isa_spec)
AC_SUBST(WITH_SIM, $with_sim)
AC_SUBST(WITH_LANGUAGES, $with_languages)

AC_ARG_WITH(endian,
	[AS_HELP_STRING([--with-endian],
		[Select the target endianess @<:@--with-endian=little@:>@])],
	[]
	)

AS_IF([test "x$with_endian" != x],
	[AC_SUBST(endian, $with_endian)],
	[AC_SUBST(endian, little)])
AC_SUBST(endian)

AC_ARG_ENABLE(multilib,
	[AS_HELP_STRING([--enable-multilib],
		[build both RV32 and RV64 runtime libraries @<:@--disable-multilib@:>@])])

AC_ARG_WITH(multilib-generator,
	[AS_HELP_STRING([--with-multilib-generator],
		[Multi-libs configuration string, only supported for bare-metal/elf toolchain, this option implied --enable-multilib])],
	[],
	[with_multilib_generator=no]
	)

AC_ARG_WITH(extra-multilib-test,
	[AS_HELP_STRING([--with-extra-multilib-test],
		[Adding extra multi-libs configuration for testing, this can be use even --disable-multilib, but be aware user need to make sure those extra multilib set can work/compatible with existing multi-libs, format: <arch>-<abi>;<arch>-<abi>  e.g: --with-extra-multilib-test="rv64gcv-lp64;rv64gcv_zba-lp64"])],
	[],
	[with_extra_multilib_test=no]
	)

AS_IF([test "x$with_multilib_generator" != xno],
	[AC_SUBST(multilib_gen,"$with_multilib_generator")],
	[AC_SUBST(multilib_gen,"")])

AS_IF([test "x$with_extra_multilib_test" != xno],
	[AC_SUBST(extra_multilib_test,"$with_extra_multilib_test")],
	[AC_SUBST(extra_multilib_test,"")])

AS_IF([test "x$enable_multilib" = xyes || test "x$with_multilib_generator" != xno],
	[AC_SUBST(multilib_flags,--enable-multilib)],
	[AC_SUBST(multilib_flags,--disable-multilib)])

# Vector extension is currently not supported on Big-endian systems.
AS_IF([test "x$enable_multilib" = xyes && test "x$endian" = xlittle],
	[AC_SUBST(glibc_multilib_names,"rv32imac-ilp32 rv32gc-ilp32d rv64imac-lp64 rv64gc-lp64d rv64gcv-lp64d")],
	[test "x$enable_multilib" = xyes],
	[AC_SUBST(glibc_multilib_names,"rv32imac-ilp32 rv32gc-ilp32d rv64imac-lp64 rv64gc-lp64d")],
	[AC_SUBST(glibc_multilib_names,"$with_arch-$with_abi")])

AS_IF([test "x$enable_multilib" = xyes],
	[AC_SUBST(newlib_multilib_names,"rv32i-ilp32 rv32iac-ilp32 rv32im-ilp32 rv32imac-ilp32 rv32imafc-ilp32f rv64imac-lp64 rv64gc-lp64d")],
	[AC_SUBST(newlib_multilib_names,"$with_arch-$with_abi")])

AS_IF([test "x$enable_multilib" = xyes],
	[AC_SUBST(musl_multilib_names,"rv32imac-ilp32 rv32gc-ilp32d rv64imac-lp64 rv64gc-lp64d")],
	[AC_SUBST(musl_multilib_names,"$with_arch-$with_abi")])

AC_ARG_ENABLE(gcc-checking,
	[AS_HELP_STRING([--enable-gcc-checking],
		[Enable gcc internal checking, it will make gcc very slow, only enable it when developing gcc @<:@--disable-gcc-checking@:>@])])

# FIXME: Stage1 self-tests fail on BE builds due to lack of RVV support. Disable them for now.
AS_IF([test "x$enable_gcc_checking" = xyes && test "x$endian" = xlittle],
	[AC_SUBST(gcc_checking, --enable-checking)],
	[test "x$endian" = xbig],
	[AC_SUBST(gcc_checking, "--enable-checking=no --disable-stage1-checking")],
	[AC_SUBST(gcc_checking, "")])

AC_ARG_WITH(cmodel,
	[AS_HELP_STRING([--with-cmodel],
		[Set the default code model. Sets the GCC driver default via --with-specs and, when --with-multilib-generator does not specify --cmodel variants, also sets CFLAGS_FOR_TARGET. @<:@--with-cmodel=medlow@:>@])],
	[],
	[with_cmodel=no]
	)

AS_IF([test "x$with_cmodel" != xno],
	[cmodel=-mcmodel=$with_cmodel
  gcc_with_specs="--with-specs='%{!mcmodel*:-mcmodel=$with_cmodel}'"],
	[test "x$enable_native" = xyes],
	[cmodel=
  gcc_with_specs=],
	[cmodel=-mcmodel=medlow
  gcc_with_specs="--with-specs='%{!mcmodel*:-mcmodel=medlow}'"])
AC_SUBST(cmodel)
AC_SUBST(gcc_with_specs)

AC_ARG_WITH(target_cflags,
	[AS_HELP_STRING([--with-target-cflags],
		[Add extra target flags for C for library code])],
	[],
	[]
	)
AC_SUBST(target_cflags, $with_target_cflags)
AC_ARG_WITH(target_cxxflags,
	[AS_HELP_STRING([--with-target-cxxflags],
		[Add extra target flags for C++ for library code])],
	[],
	[]
	)
AC_SUBST(target_cxxflags, $with_target_cxxflags)

AC_ARG_WITH(prebuilt-qemu,
	[AS_HELP_STRING([--with-prebuilt-qemu=DIR],
		[Run the tests with DIR/bin/qemu-riscv64 and qemu-riscv32,
		 instead of building QEMU])],
	[],
	[with_prebuilt_qemu=no])
AC_ARG_WITH(prebuilt-dejagnu,
	[AS_HELP_STRING([--with-prebuilt-dejagnu=DIR],
		[Run the tests with DIR/bin/runtest, instead of building
		 DejaGnu])],
	[],
	[with_prebuilt_dejagnu=no])

prebuilt_qemu=
AS_IF([test "x$with_prebuilt_qemu" != xno],
	[prebuilt_qemu=`cd "$with_prebuilt_qemu/bin" 2>/dev/null && pwd -P`
	 AS_IF([test ! -x "$prebuilt_qemu/qemu-riscv64" && test ! -x "$prebuilt_qemu/qemu-riscv32"],
		[AC_MSG_ERROR([no bin/qemu-riscv64 or bin/qemu-riscv32 in $with_prebuilt_qemu])])
	 AS_IF([test "x$enable_qemu_system" = xyes],
		[AC_MSG_ERROR([--enable-qemu-system does not work with --with-prebuilt-qemu])])
	 AS_CASE([" $components "],
		[*" qemu "*], [AC_MSG_ERROR([--with-prebuilt-qemu does not work with qemu in --with-components])])])
AC_SUBST(prebuilt_qemu)

prebuilt_dejagnu=
AS_IF([test "x$with_prebuilt_dejagnu" != xno],
	[prebuilt_dejagnu=`cd "$with_prebuilt_dejagnu/bin" 2>/dev/null && pwd`
	 AS_IF([test ! -x "$prebuilt_dejagnu/runtest"],
		[AC_MSG_ERROR([no bin/runtest in $with_prebuilt_dejagnu])])
	 dnl A directory with only runtest, because the other programs next to it,
	 dnl such as those in /usr/bin, must not come first in PATH.
	 rm -rf prebuilt-dejagnu
	 mkdir prebuilt-dejagnu
	 printf '#!/bin/sh\nexec "%s/runtest" "$@"\n' "$prebuilt_dejagnu" > prebuilt-dejagnu/runtest
	 chmod +x prebuilt-dejagnu/runtest
	 prebuilt_dejagnu=`pwd`/prebuilt-dejagnu])
AC_SUBST(prebuilt_dejagnu)

AC_CONFIG_FILES([Makefile])
AC_CONFIG_FILES([scripts/wrapper/awk/awk], [chmod +x scripts/wrapper/awk/awk])
AC_CONFIG_FILES([scripts/wrapper/sed/sed], [chmod +x scripts/wrapper/sed/sed])

AC_ARG_WITH(host,
	[AS_HELP_STRING([--with-host=x86_64-w64-mingw32],
		[Sets the host for the tools, you probably want nothing])],
	[],
	[with_host=default]
	)

AS_IF([test "x$with_host" != xdefault],
	[AC_SUBST(configure_host,--host=$with_host)
	 host_tool_prefix=$with_host-],
	[AC_SUBST(configure_host,"")
	 host_tool_prefix=])

# With --with-host, CC and the like are for the machine that runs the build,
# and these are for the machine that runs the toolchain.
m4_foreach([tool], [[CC, gcc], [CXX, g++], [AR, ar], [NM, nm], [RANLIB, ranlib], [STRIP, strip]],
  [AS_IF([test "x$host_tool_prefix" = x],
	[HOST_[]m4_car(tool)=$m4_car(tool)],
	[HOST_[]m4_car(tool)=`command -v ${host_tool_prefix}m4_unquote(m4_cdr(tool))`])
AC_SUBST(HOST_[]m4_car(tool))
])

AC_ARG_WITH(host-libs,
	[AS_HELP_STRING([--with-host-libs=static],
		[Build the libraries that the host programs use, such as GMP,
		 and link them statically, or use those of the host with
		 --with-host-libs=system. @<:@static on Linux@:>@])])

AS_CASE([$with_host_libs],
	[system],
	[AS_IF([test "x$host_toolchain" != x],
		[AC_MSG_ERROR([--with-host-toolchain needs --with-host-libs=static])])],
	[static | ""],
	[dnl These bring their own host compiler or libraries.
	 AS_IF([test "x$with_host" != xdefault || test "x$enable_host_gcc" = xyes || test "x$enable_host_static_libs" = xyes || test "`uname -s`" != Linux],
		[AS_IF([test "x$with_host_libs" = xstatic],
			[AC_MSG_ERROR([--with-host-libs=static needs a Linux host, and does not work with --with-host, --enable-host-gcc or --enable-host-static-libs])])
		 with_host_libs=system],
		[with_host_libs=static])],
	[AC_MSG_ERROR([unknown value for --with-host-libs: $with_host_libs])])

AS_IF([test "x$with_host_libs" = xsystem && test "x$host_libs_shared_dir" != x],
	[AC_MSG_ERROR([--with-host-libs-dir needs --with-host-libs=static])])

AS_IF([test "x$host_toolchain" = x],
	[set_host_libs_dir "$CC `$CC --version` $CXX `$CXX --version` `getconf GNU_LIBC_VERSION 2>/dev/null`"])
AC_SUBST(host_libs_dir)

host_pkg_config_dir=
AS_IF([test "x$with_host_libs" = xstatic],
	[NEED_GCC_EXTERNAL_LIBRARIES=false
	 AS_IF([test "x$host_toolchain" = x],
		[host_tools_dir=`pwd`/host-tools
		 host_pkg_config=`command -v pkg-config`
		 "$srcdir/scripts/host-libs/wrap.sh" "$host_tools_dir" "$host_libs_dir" "$host_pkg_config" "$CC" "$CXX" ||
		   AC_MSG_ERROR([could not set up the host libraries])
		 HOST_CC=$host_tools_dir/bin/gcc
		 HOST_CXX=$host_tools_dir/bin/g++
		 host_pkg_config_dir=$host_tools_dir/pkg-config])])
AC_SUBST(with_host_libs)
AC_SUBST(host_pkg_config_dir)

AC_ARG_WITH(system-zlib,
	[AS_HELP_STRING([--without-system-zlib],
		[use the builtin copy of zlib from GCC])],
	[],
	[with_system_zlib=yes]
	)

AS_IF([test "x$with_system_zlib" != xno],
	[AC_SUBST(with_system_zlib,--with-system-zlib)],
	[AC_SUBST(with_system_zlib,--without-system-zlib)])

AC_ARG_WITH(guile,
	[AS_HELP_STRING([--with-guile],[Set which guile to use, if any])],
	[],
	[with_guile=default]
	)

AS_IF([test "x$with_guile" != xdefault],
	[AC_SUBST(with_guile,--with-guile=$with_guile)],
	[AC_SUBST(with_guile,"")])

AC_ARG_ENABLE(gdb,
	[AS_HELP_STRING([--disable-gdb],
		[Don't build GDB, as it's not upstream])])

AS_IF([test "x$enable_gdb" != xno],
	[AC_SUBST(enable_gdb, --enable-gdb)],
	[AC_SUBST(enable_gdb, --disable-gdb)])

AC_ARG_ENABLE(llvm,
	[AS_HELP_STRING([--enable-llvm],
		[Build LLVM (clang)])])

AS_IF([test "x$enable_llvm" = xyes],
	[AC_SUBST(enable_llvm, --enable-llvm)],
	[AC_SUBST(enable_llvm, --disable-llvm)])

# The musl and uClibc toolchains build a single-variant GCC
# (--disable-multilib) and wire no per-variant runtime, so multilib is not
# available for them.  Reject it rather than silently ignoring the request.
AS_IF([test "x$multilib_flags" = x--enable-multilib],
	[AS_CASE([$default_target],
		[musl | uclibc | picolibc],
		[AC_MSG_ERROR([multilib is not supported for the $default_target toolchain])])])

# There is no Clang runtime build for the uClibc toolchain, so --enable-llvm
# would configure cleanly and then fail at make time.  Reject it up front.
AS_IF([test "x$enable_llvm" = x--enable-llvm],
	[AS_CASE([$default_target],
		[uclibc | picolibc],
		[AC_MSG_ERROR([LLVM is not supported for the $default_target toolchain])])])

AC_ARG_ENABLE(host-gcc,
	[AS_HELP_STRING([--enable-host-gcc],
		[Build host GCC to build cross toolchain])])

AS_IF([test "x$enable_host_gcc" = xyes],
	[AC_SUBST(enable_host_gcc, --enable-host-gcc)],
	[AC_SUBST(enable_host_gcc, --disable-host-gcc)])

AS_IF([test "x$host_toolchain" != x],
	[AS_IF([test "x$enable_host_gcc" = xyes || test "x$enable_host_static_libs" = xyes || test "x$with_host" != xdefault],
		[AC_MSG_ERROR([--with-host-toolchain does not work with --enable-host-gcc, --enable-host-static-libs or --with-host])])])

AC_ARG_ENABLE(strip,
	[AS_HELP_STRING([--enable-strip],
		[Strip debug symbols at install time])])

AS_IF([test "x$enable_strip" = xyes],
	[AC_SUBST(install_target, install-strip)],
	[AC_SUBST(install_target, install)])

AS_IF([test "x$enable_strip" = xyes],
	[AC_SUBST(enable_strip_qemu, -Dstrip=true)])

AC_DEFUN([AX_ARG_WITH_SRC],
  [{m4_pushdef([opt_name], with_$1_src)
  AC_ARG_WITH($1-src,
	[AS_HELP_STRING([--with-$1-src],[Set $1 source path, use builtin source by default])],
	[],
	[opt_name=default]
	)
AS_IF([test "x$opt_name" != xdefault],
	[AC_SUBST(opt_name,$opt_name)],
	[AC_SUBST(opt_name,"\$(srcdir)/$2")])
m4_popdef([opt_name])
}])

AX_ARG_WITH_SRC(gcc, gcc)
AX_ARG_WITH_SRC(binutils, binutils)
AX_ARG_WITH_SRC(newlib, newlib)
AX_ARG_WITH_SRC(picolibc, picolibc)
AX_ARG_WITH_SRC(glibc, glibc)
AX_ARG_WITH_SRC(musl, musl)
AX_ARG_WITH_SRC(uclibc, uclibc-ng)
AX_ARG_WITH_SRC(gdb, gdb)
AX_ARG_WITH_SRC(qemu, qemu)
AX_ARG_WITH_SRC(spike, spike)
AX_ARG_WITH_SRC(pk, pk)
AX_ARG_WITH_SRC(llvm, llvm)
AX_ARG_WITH_SRC(dejagnu, dejagnu)

AC_ARG_WITH(linux-headers-src,
	[AS_HELP_STRING([--with-linux-headers-src],[Set linux-headers source path, use builtin source by default])],
	[],
	[with_linux_headers_src=default]
	)

AS_IF([test "x$with_linux_headers_src" != xdefault],
	[AC_SUBST(with_linux_headers_src,$with_linux_headers_src)],
	[AC_SUBST(with_linux_headers_src,"\$(srcdir)/linux-headers/include")])

AC_ARG_ENABLE(libsanitizer,
	[AS_HELP_STRING([--enable-libsanitizer],
		[Build libsanitizer, which only supports rv64])])

AS_IF([test "x$enable_libsanitizer" = xyes],
	[AC_SUBST(enable_libsanitizer, --enable-libsanitizer)],
	[AC_SUBST(enable_libsanitizer, --disable-libsanitizer)])

AC_ARG_ENABLE(qemu_system,
	[AS_HELP_STRING([--enable-qemu-system],
		[Build qemu with system-mode emulation])])

AS_IF([test "x$enable_qemu_system" = xyes],
	[AC_SUBST(qemu_targets, [riscv64-linux-user,riscv32-linux-user,riscv64-softmmu,riscv32-softmmu])],
	[AC_SUBST(qemu_targets, [riscv64-linux-user,riscv32-linux-user])])

AC_OUTPUT
