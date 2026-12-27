"""Link Blood's static library and the CPython adapter into one extension."""
from pathlib import Path
import os
import subprocess
import sys

from setuptools import Extension, setup
from setuptools.command.build_ext import build_ext


class BuildBlood(build_ext):
    def build_extensions(self):
        out = Path(self.build_temp).resolve()
        out.mkdir(parents=True, exist_ok=True)
        archive = out / "libbloodjson.a"
        env = os.environ.copy()
        # Wheels should work on older CPUs too. Developers can explicitly
        # choose BLOOD_CPU=native when building for only the current host.
        env.setdefault("BLOOD_CPU", "generic")
        subprocess.run(
            [
                os.environ.get("BLOOD", "blood"), "build", "pybridge",
                "--release", "--opt", "3", "--emit", "staticlib",
                "--emit-header", str(out / "bj.h"),
                "-o", str(archive),
            ], check=True, env=env,
        )
        for ext in self.extensions:
            ext.include_dirs.append(str(out))
            ext.extra_objects.append(str(archive))
            ext.depends.append(str(archive))
        super().build_extensions()


setup(
    cmdclass={"build_ext": BuildBlood},
    ext_modules=[
        Extension(
            "bloodjson._native",
            ["python/native.c"],
            extra_compile_args=["-std=c11", "-O3", "-fvisibility=hidden"],
            extra_link_args=(
                ["-Wl,--exclude-libs,ALL", "-Wl,--gc-sections"]
                if sys.platform.startswith("linux")
                else ["-Wl,-exported_symbol,_PyInit__native"]
            ),
        )
    ],
)
