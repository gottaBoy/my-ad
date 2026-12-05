"""Synthetic ELF/link protocol fixtures; no genuine compiler, linker, UE or target executes."""

from contextlib import contextmanager
import ast
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import resource
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


build = load("t7_build_fixtures", ROOT / "tests/test_carla_isolated_build.py")
task, runner = build.task, build.launcher
link = load("t7_link_helper", ROOT / "scripts/carla/ue_final_link_evidence.py")
SYMBOLS = ("pthread_create", "pthread_join", "_ZNSt3__16thread4joinEv")
# Parent task-limit mocks must not disable the child's real pre-exec limits.
SET_CHILD_LIMIT = resource.setrlimit


def fixture_elf(*, machine=183, kind=2, symbols=SYMBOLS, undefined=False):
    names = b"\0.shstrtab\0.strtab\0.symtab\0.text\0"
    strings, entries = b"\0", [bytes(24)]
    for name in symbols:
        position = len(strings)
        strings += name.encode() + b"\0"
        entries.append(struct.pack("<IBBHQQ", position, 0x12, 0, 0 if undefined else 4, 1, 1))
    data, sections = bytearray(64), [bytes(64)]
    for label, kind_number, content, linked, entry_size in (
        (".shstrtab", 3, names, 0, 0), (".strtab", 3, strings, 0, 0),
        (".symtab", 2, b"".join(entries), 2, 24), (".text", 1, b"inert", 0, 0),
    ):
        data.extend(bytes((-len(data)) % 8))
        position = len(data)
        data.extend(content)
        sections.append(struct.pack("<IIQQQQIIQQ", names.index(label.encode()), kind_number,
                                    0, 0, position, len(content), linked, 0, 8, entry_size))
    data.extend(bytes((-len(data)) % 8))
    offset = len(data)
    data.extend(b"".join(sections))
    header = bytearray(16)
    header[:6] = b"\x7fELF\x02\x01"
    data[:64] = struct.pack("<16sHHIQQQIHHHHHH", bytes(header), kind, machine, 1,
                            0, 0, offset, 0, 64, 0, 0, 64, len(sections), 1)
    return bytes(data)


def child_limits():
    os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:2])
    SET_CHILD_LIMIT(resource.RLIMIT_AS, (1024**3, 1024**3))
    SET_CHILD_LIMIT(resource.RLIMIT_CPU, (3, 3))
    SET_CHILD_LIMIT(resource.RLIMIT_CORE, (0, 0))
    SET_CHILD_LIMIT(resource.RLIMIT_FSIZE, (16 * 1024**2, 16 * 1024**2))


class FinalLinkTests(unittest.TestCase):
    setUp = build.IsolatedBuildTests.setUp
    run_fixture = build.IsolatedBuildTests.run_fixture
    compile_case = build.CompileOnlyRunnerTests.compile_case

    @contextmanager
    def case(self):
        with self.compile_case() as fixture:
            fixture.receipt.update(schema_version=3, execution_profile=task.COMPILE_LINK_PROFILE)
            build.put(fixture.run / "preparation.json", json.dumps(fixture.receipt).encode())
            build.put(fixture.support / task.LINK_HELPER,
                      (ROOT / "scripts/carla" / task.LINK_HELPER).read_bytes())
            build.put(fixture.support / task.PRIVATE_HELPER,
                      (ROOT / "scripts/carla" / task.PRIVATE_HELPER).read_bytes())
            build.put(fixture.support / "patches" / task.PRIVATE_PATCH,
                      (ROOT / "scripts/carla/patches" / task.PRIVATE_PATCH).read_bytes())
            build.put(fixture.support.parent.parent / "config/carla" / task.PRIVATE_CATALOG,
                      (ROOT / "config/carla" / task.PRIVATE_CATALOG).read_bytes())
            build.put(fixture.support.parent.parent / "config/carla/private-link-ubt-assets-20261205.json",
                      (ROOT / "config/carla/private-link-ubt-assets-20261205.json").read_bytes())
            source = (ROOT / "scripts/carla/ue_compile_evidence.py").read_text()
            parser_functions = [
                ast.get_source_segment(source, node) for node in ast.parse(source).body
                if isinstance(node, ast.FunctionDef) and node.name in ("_require", "_json", "_tokens", "_quote")
            ]
            parser_source = (
                "\nimport shlex\nTEXT_BYTES=4*1024**2\nMAX_ARGUMENTS=20000\nMAX_LINE=1024**2\n"
                + "\n\n".join(parser_functions) + "\n")
            evidence_path = fixture.support / task.COMPILE_HELPERS[1]
            build.put(evidence_path, evidence_path.read_bytes() + parser_source.encode())
            original_build = fixture.build
            fixture.object_path = fixture.roots["carla"] / task.TARGET_INTERMEDIATE / "Final.o"
            fixture.response_path = fixture.object_path.with_suffix(".rsp")
            fixture.original_tokens = [
                "-nostdlib", "-target", "aarch64-unknown-linux-gnueabi", "-fuse-ld=lld",
                "-Wl,--unresolved-symbols=report-all", str(fixture.object_path),
                "-o", str(fixture.roots["carla"] / task.BINARY),
            ]
            fixture.link_mode = "success"
            fixture.mutate_response = lambda tokens: tokens
            fixture.after_ubt = lambda output: None
            def ubt(output, mode):
                code = original_build(output, "failure" if mode == "failure" else "noop")
                if code:
                    return code
                build.put(fixture.roots["carla"] / task.BINARY, fixture_elf())
                build.put(fixture.roots["carla"] / task.RECEIPT, json.dumps(build.target_receipt()).encode())
                build.put(fixture.object_path, fixture_elf(kind=1))
                tokens = fixture.mutate_response(fixture.original_tokens.copy())
                parser = link.adjacent_evidence()
                build.put(fixture.response_path, parser._quote(tokens))
                clang = fixture.roots["ue"] / task.SDK_BIN / "clang++"
                logs = parser._quote([str(clang), "@" + str(fixture.response_path)]).replace(b"\n", b" ").strip() + b"\n"
                for name in ("ubt.stdout", "ubt.log"):
                    build.put(output / name, logs)
                fixture.after_ubt(output)
                return 0
            original_support = task.link_support
            def support():
                helper, identity = original_support()
                if fixture.link_mode == "timeout":
                    collect = helper.collect_final_link_evidence
                    def bounded(*args, **kwargs):
                        kwargs["deadline"] = min(kwargs["deadline"], task.time.monotonic() + 0.05)
                        return collect(*args, **kwargs)
                    helper.collect_final_link_evidence = bounded
                return helper, identity
            original_private = task.private_support
            private_proof = {"status": "PRIVATE_UBT_BUILT", "source_commit":
                             "5502950e1644fc3863fbd7274150d36c7ff3523c", "exit": 0,
                             "synthetic_fixture_only": True}
            def private_support():
                helper, catalog, patch, sources = original_private()
                def synthetic_bootstrap(roots, output, **kwargs):
                    (output / "private-ubt").mkdir(mode=0o700)
                    task.write_json(output / "private-ubt/private-ubt.json", private_proof)
                    return {"path": "private-ubt/private-ubt.json",
                            **task.file_identity(output / "private-ubt/private-ubt.json")}
                helper.build_private_ubt = synthetic_bootstrap
                helper.validate_private_ubt = lambda *args, **kwargs: private_proof
                return helper, catalog, patch, sources
            original_api = task.evidence_api
            def api():
                value = original_api()
                value.ROOTS = fixture.roots
                return value
            actual_popen = subprocess.Popen
            def popen(args, **kwargs):
                require = unittest.TestCase()
                require.assertEqual(args[0], str(fixture.roots["ue"] / task.SDK_BIN / "clang++"))
                mode = fixture.link_mode
                program = (
                    "import pathlib,shlex,sys,time; "
                    "a=shlex.split(pathlib.Path(sys.argv[1][1:]).read_text()); "
                    + ("time.sleep(10); " if mode == "timeout" else "")
                    + ("sys.stdout.write('x'*4096); sys.stdout.flush(); time.sleep(1); "
                       if mode == "log" else "")
                    + ("sys.exit(7); " if mode == "exit" else "")
                    + "p=pathlib.Path(a[a.index('-o')+1]); "
                    + "p.write_bytes(pathlib.Path(" + repr(str(fixture.roots["carla"] / task.BINARY)) + ").read_bytes()); "
                    + "m=next(x.split('=',1)[1] for x in a if x.startswith('-Wl,-Map=')); "
                    + "i=[x for x in a if x.endswith(('.o','.a','.so'))]; "
                    + "pathlib.Path(m).write_text('Cross Reference Table\\n'+"
                    + repr("".join(name + " " + str(fixture.object_path) + "\n" for name in SYMBOLS)) + "); "
                    + "print('\\n'.join(i)); "
                    + ("p.write_bytes(b'forged'); " if mode == "wrong-output" else "")
                    + ("pathlib.Path(" + repr(str(fixture.roots["ue"] / task.SDK_BIN / "clang++"))
                       + ").write_bytes(b'changed tool'); " if mode == "tool-drift" else "")
                )
                kwargs["preexec_fn"] = child_limits
                return actual_popen([sys.executable, "-I", "-B", "-S", "-c", program, args[1]], **kwargs)
            with mock.patch.object(fixture, "build", side_effect=ubt), \
                    mock.patch.object(task, "link_support", side_effect=support), \
                    mock.patch.object(task, "private_support", side_effect=private_support), \
                    mock.patch.object(runner, "validate_private_tool", return_value=private_proof), \
                    mock.patch.object(task, "evidence_api", side_effect=api), \
                    mock.patch.object(subprocess, "Popen", side_effect=popen):
                yield fixture

    def execute(self, **kwargs):
        return self.run_fixture(profile=task.COMPILE_LINK_PROFILE, mode="noop", **kwargs)

    def test_explicit_profile_command_mapping_and_old_defaults(self):
        self.assertEqual(task.fixed_command(task.COMPILE_LINK_PROFILE),
                         task.fixed_command(task.COMPILE_ONLY_PROFILE)[:-1])
        self.assertEqual(task.fixed_command(), build.FIXED_COMMAND)
        self.assertEqual(task.treatment_profile(task.COMPILE_LINK_PROFILE), task.COMPILE_ONLY_PROFILE)
        self.assertEqual(task.process_fsize(task.COMPILE_LINK_PROFILE), 2199023255552)
        self.assertEqual(runner.plan(self.base / "baseline-link", task.COMPILE_LINK_PROFILE)["preparation_schema"], 3)
        with self.compile_case() as fixture, self.assertRaises(ValueError):
            runner.validate_receipt(fixture.run, fixture.receipt, task.COMPILE_LINK_PROFILE)
        with self.case() as fixture:
            runner.validate_receipt(fixture.run, fixture.receipt, task.COMPILE_LINK_PROFILE)
            for old in (task.CONTROL, task.DOTNET_FSIZE_PROFILE, task.COMPILE_ONLY_PROFILE):
                with self.subTest(old=old), self.assertRaises(ValueError):
                    runner.validate_receipt(fixture.run, fixture.receipt, old)

    def test_synthetic_real_helper_link_proof_and_host_validation(self):
        with self.case() as fixture:
            result = self.execute()
            self.assertEqual(result["status"], "LINK_PASS_PARTIAL", result["errors"])
            value = result["task_result"]
            self.assertEqual(value["task_exit"], 0)
            self.assertEqual(value["ubt_exit"], 0)
            self.assertEqual(value["thread_start_linkage"], "RESOLVED_FINAL_LINK")
            self.assertFalse(value["full_action_binding"])
            self.assertEqual(value["scope"], task.SCOPE)
            self.assertTrue(result["original_sources_preserved"])
            self.assertTrue(result["cleaned"])
            output = Path(result["attempt_dir"]) / "output"
            self.assertFalse((output / "stage").exists())
            proof = json.loads((output / "link/link-evidence.json").read_bytes())
            self.assertEqual(set(proof), link.TOP)
            self.assertEqual(proof["command"][0], str(fixture.roots["ue"] / task.SDK_BIN / "clang++"))
            self.assertEqual(proof["exit"], 0)
            self.assertEqual(proof["products"]["final.elf"], task.file_identity(fixture.roots["carla"] / task.BINARY))
            self.assertEqual(set(proof["resolution"]), set(SYMBOLS))

    def test_used_preparation_cannot_be_rebuilt(self):
        with self.case() as fixture:
            build.put(fixture.run / "output/prior-attempt/something", b"used")
            result = self.execute()
            self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
            self.assertFalse(result["container_started"])
            self.assertIsNone(self.docker)

    def test_ignored_unresolved_unknown_tools_and_inputs_fail_before_replay(self):
        for flag in ("-Wl,--unresolved-symbols=ignore-in-shared-libs", "-Wl,--allow-shlib-undefined",
                     "-fplugin=/tmp/tool.so", "-Xlinker", "/usr/lib/libpthread.so", "-lmissing"):
            with self.subTest(flag=flag), self.case() as fixture:
                fixture.mutate_response = lambda tokens: tokens + [flag]
                result = self.execute()
                self.assertEqual(result["status"], "BUILD_TASK_FAILED", result["errors"])
                self.assertEqual(result["task_result"]["failure_stage"], "final-link-evidence")
                output = Path(result["attempt_dir"]) / "output"
                self.assertTrue((output / "link/link-incomplete.json").exists())
                self.assertFalse((output / "link/exit.json").exists())

    def test_forged_or_missing_link_proof_and_outputs_cannot_pass(self):
        for mode in ("proof", "elf", "receipt", "map", "exit", "rsp"):
            with self.subTest(mode=mode), self.case():
                def mutate(value, docker):
                    output = docker.attempt / "output"
                    if mode == "proof":
                        value["link_evidence"]["sha256"] = "0" * 64
                    elif mode == "receipt":
                        build.put(self.fixture.roots["carla"] / task.RECEIPT, b"{}")
                    else:
                        name = {"elf": "final.elf", "map": "final.map", "exit": "exit.json",
                                "rsp": "final.rsp"}[mode]
                        build.put(output / "link" / name, b"forged")
                result = self.execute(result_mutation=mutate)
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertTrue(result["cleaned"])

    def test_real_protocol_raw_exit_timeout_log_disk_and_wrong_output(self):
        for mode in ("exit", "timeout", "log", "wrong-output", "disk"):
            with self.subTest(mode=mode), self.case() as fixture:
                fixture.link_mode = mode
                patches = []
                if mode == "log":
                    patches.append(mock.patch.object(task, "MAX_LOG", 1024))
                if mode == "disk":
                    original_disk = task.check_disk_budget
                    def disk(output, initial_free, additional=0):
                        if (output / "link").exists():
                            raise ValueError("BUILD_RESERVE: synthetic link budget stop")
                        return original_disk(output, initial_free, additional)
                    patches.append(mock.patch.object(task, "check_disk_budget", side_effect=disk))
                from contextlib import ExitStack
                with ExitStack() as stack:
                    for patch in patches:
                        stack.enter_context(patch)
                    result = self.execute()
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED" if mode == "disk" else "BUILD_TASK_FAILED",
                                 result["errors"])
                self.assertEqual(result["task_result"]["ubt_exit"], 0)
                retention = result["task_result"]["derived_failure_retention"]
                self.assertEqual(retention["status"], "INCOMPLETE")
                self.assertIn("BUILD_GROUP_INCOMPLETE", retention["error"])
                self.assertEqual(result["host_failure_retention"]["status"],
                                 "INCOMPLETE" if mode == "disk" else "BOUNDED_HOST_FAILURE_PRODUCTS")
                self.assertTrue(result["cleaned"])
                output = Path(result["attempt_dir"]) / "output"
                if mode in ("exit", "timeout"):
                    self.assertEqual(json.loads((output / "link/exit.json").read_bytes())["exit"],
                                     -9 if mode == "timeout" else 7)

    def test_host_oom_missing_result_and_monitor_failures_use_reaped_fallback(self):
        for mode in ("oom", "missing-result", "host-monitor"):
            with self.subTest(mode=mode), self.case() as fixture:
                original = fixture.task_run
                def run_without_result(output, *args, **kwargs):
                    value = original(output, *args, **kwargs)
                    (output / "task-result.json").unlink()
                    return value
                low = [False]
                def finished(value, docker):
                    low[0] = True
                def oom(value, docker):
                    if docker.started:
                        value["State"]["OOMKilled"] = True
                        value["State"]["ExitCode"] = 137
                from contextlib import ExitStack
                with ExitStack() as stack:
                    if mode == "missing-result":
                        stack.enter_context(mock.patch.object(fixture, "task_run", side_effect=run_without_result))
                    if mode == "host-monitor":
                        stack.enter_context(mock.patch.object(runner, "available_bytes",
                            side_effect=lambda fd: 0 if low[0] else build.FREE_SPACE.free))
                    result = self.execute(**({"mutate": oom} if mode == "oom" else
                                             {"result_mutation": finished} if mode == "host-monitor" else {}))
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED", result["errors"])
                self.assertEqual(result["source_to_binary"], "UNKNOWN")
                self.assertTrue(result["cleaned"], result["errors"])
                self.assertTrue(result["cleanup"]["stopped"])
                self.assertEqual(result["cleanup"]["remove_response"], result["container_id"])
                retention = result["host_failure_retention"]
                self.assertEqual(retention["status"], "BOUNDED_HOST_FAILURE_PRODUCTS", retention)
                self.assertEqual(retention["verification"], "INCOMPLETE")
                if mode == "oom":
                    self.assertTrue(result["container_postbuild_state"]["OOMKilled"])
                elif mode == "host-monitor":
                    self.assertTrue(result["host_disk_monitor"]["errors"])
                    self.assertIn("stop", self.docker.calls)
                output = Path(result["attempt_dir"]) / "output"
                self.assertFalse((output / "stage").exists())
                self.assertTrue((output / "private-ubt/failed-private-ubt-provenance.json").exists())

    def test_supported_elf_architecture_symbols_and_missing_resolution(self):
        path = self.base / "synthetic.elf"
        for kwargs, accepted in (({}, True), ({"machine": 62}, False),
                                 ({"symbols": ("pthread_create",)}, False), ({"undefined": True}, False)):
            with self.subTest(kwargs=kwargs):
                build.put(path, fixture_elf(**kwargs))
                if accepted:
                    self.assertEqual(link.elf_evidence(path, task.evidence_api())["machine"], 183)
                else:
                    with self.assertRaises(ValueError):
                        link.elf_evidence(path, task.evidence_api())

    def test_missing_ambiguous_response_wrong_tool_output_and_architecture_fail(self):
        for mode in ("missing", "duplicate", "wrong-tool", "wrong-output", "wrong-object", "wrong-elf"):
            with self.subTest(mode=mode), self.case() as fixture:
                def alter(output):
                    if mode == "missing":
                        fixture.response_path.unlink()
                    elif mode == "duplicate":
                        build.put(fixture.response_path.with_name("Other.rsp"), fixture.response_path.read_bytes())
                    elif mode == "wrong-tool":
                        build.put(output / "ubt.stdout", b"/usr/bin/cc @untrusted.rsp\n")
                    elif mode == "wrong-output":
                        tokens = fixture.original_tokens.copy()
                        tokens[-1] = str(fixture.roots["carla"] / "wrong")
                        build.put(fixture.response_path, link.adjacent_evidence()._quote(tokens))
                    elif mode == "wrong-object":
                        build.put(fixture.object_path, fixture_elf(machine=62, kind=1))
                    else:
                        build.put(fixture.roots["carla"] / task.BINARY, fixture_elf(machine=62))
                fixture.after_ubt = alter
                result = self.execute()
                self.assertEqual(result["status"], "BUILD_TASK_FAILED", result["errors"])
                self.assertEqual(result["task_result"]["failure_stage"], "final-link-evidence")
                self.assertTrue(result["cleaned"])

    def test_tool_drift_and_missing_or_forged_compile_proof_cannot_pass(self):
        with self.case() as fixture:
            fixture.link_mode = "tool-drift"
            result = self.execute()
            self.assertEqual(result["status"], "BUILD_TASK_FAILED", result["errors"])
            self.assertTrue(any("tool drift" in error["error"] for error in result["task_result"]["errors"]))
        for mode in ("missing", "forged"):
            with self.subTest(mode=mode), self.case():
                def mutate(value, docker):
                    path = docker.attempt / "output/selected/compile-evidence.json"
                    if mode == "missing":
                        path.unlink()
                    else:
                        proof = json.loads(path.read_bytes())
                        proof["macro_scan"]["CARLA_UE_COMPILE_ONLY_20261205"] = "0"
                        build.put(path, json.dumps(proof).encode())
                        value["compile_evidence"].update(task.file_identity(path))
                result = self.execute(result_mutation=mutate)
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertTrue(result["cleaned"])

    def test_mapped_host_reconstructs_exact_response_and_rehashes_link_inputs(self):
        with self.case() as fixture:
            result = self.execute()
            self.assertEqual(result["status"], "LINK_PASS_PARTIAL", result["errors"])
            output = Path(result["attempt_dir"]) / "output"
            built = result["task_result"]
            before = runner.read_inventory(output / "artifacts-before.jsonl")
            after = runner.read_inventory(output / "artifacts-after.jsonl")
            mapped = {}
            for key, source in fixture.roots.items():
                mapped[key] = self.base / ("host-link-" + key)
                shutil.copytree(source, mapped[key], symlinks=True)
            api = task.evidence_api()
            proof = json.loads((output / "selected/compile-evidence.json").read_bytes())
            value = link.validate_final_link_evidence(
                output, mapped, built["link_evidence"], before, after,
                task_api=api, compile_evidence=proof, tools=built["tools"],
                image_link_inputs=task.image_link_seal(
                    output.parent / "input" / task.IMAGE_LINK_MANIFEST,
                    output.parent / "input" / task.IMAGE_LINK_COPY))
            self.assertEqual(value["status"], "FINAL_LINK_PASS_PARTIAL")
            build.put(mapped["carla"] / fixture.object_path.relative_to(fixture.roots["carla"]),
                      fixture_elf(kind=1, symbols=("wrong",)))
            with self.assertRaisesRegex(ValueError, "after inventory|input binding"):
                link.validate_final_link_evidence(
                    output, mapped, built["link_evidence"], before, after,
                    task_api=api, compile_evidence=proof, tools=built["tools"],
                    image_link_inputs=task.image_link_seal(
                        output.parent / "input" / task.IMAGE_LINK_MANIFEST,
                        output.parent / "input" / task.IMAGE_LINK_COPY))

    def test_cached_final_product_and_helper_mutation_are_rejected(self):
        with self.case() as fixture:
            build.put(fixture.roots["carla"] / task.BINARY, fixture_elf())
            result = self.execute()
            self.assertEqual(result["status"], "BUILD_TASK_FAILED", result["errors"])
            self.assertEqual(result["task_result"]["failure_stage"], "inventory-before")
        with self.case():
            def mutate(value, docker):
                path = docker.attempt / "input" / task.LINK_HELPER
                build.put(path, path.read_bytes() + b"\n")
            result = self.execute(result_mutation=mutate)
            self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
            self.assertTrue(result["cleaned"])

    def test_current_stock_toolchain_is_concretely_incomplete_without_any_execution(self):
        root = self.base / "stock-ue"
        source = root / "Engine/Source/Programs/UnrealBuildTool/Platform/Linux/LinuxToolChain.cs"
        build.put(source, b'Arguments.Add("-Wl,--unresolved-symbols=ignore-in-shared-libs");\n')
        with mock.patch.object(subprocess, "Popen", side_effect=AssertionError("must not execute")), \
                self.assertRaisesRegex(ValueError, "ignores unresolved"):
            link.link_preflight({"ue": root}, task_api=task.evidence_api(), deadline=task.time.monotonic() + 5)

    def test_adjacent_copied_link_helper_loads_under_isolated_python(self):
        packet = self.base / "link-packet"
        packet.mkdir(mode=0o700)
        for name in ("isolated_build_task.py", task.LINK_HELPER, *task.COMPILE_HELPERS):
            build.put(packet / name, (ROOT / "scripts/carla" / name).read_bytes())
        build.put(packet / task.COMPILE_CATALOG,
                  (ROOT / "config/carla" / task.COMPILE_CATALOG).read_bytes())
        program = (
            "import importlib.util,sys; from pathlib import Path; p=Path(sys.argv[1]); "
            "s=importlib.util.spec_from_file_location('t',p/'isolated_build_task.py'); "
            "m=importlib.util.module_from_spec(s); s.loader.exec_module(m); "
            "h,i=m.link_support(); assert h.PROFILE==m.COMPILE_LINK_PROFILE; "
            "assert h.adjacent_evidence().DERIVED_BYTES==16*1024**3"
        )
        observed = subprocess.run(
            [sys.executable, "-I", "-B", "-S", "-c", program, str(packet)],
            capture_output=True, timeout=5, check=False, preexec_fn=child_limits)
        self.assertEqual(observed.returncode, 0, observed.stderr)
        self.assertFalse((packet / "__pycache__").exists())

    def test_preparation_schema3_omits_only_fixed_final_products(self):
        prepare = load("t7_preparation_mapping", ROOT / "scripts/carla/prepare_isolated_baseline.py")
        sources = {key: self.base / key for key in ("carla", "ue", "cmake_cache")}
        for path in sources.values():
            path.mkdir(mode=0o700)
        for name in ("CarlaUnreal", "CarlaUnreal.target", "keep.so"):
            build.put(sources["carla"] / task.PROJECT / "Binaries/LinuxArm64" / name, b"fixture")
        report = prepare.base_receipt(sources, self.base / "baseline-link", prepare.LIMITS,
                                      task.COMPILE_LINK_PROFILE)
        self.assertEqual(report["schema_version"], 3)
        self.assertEqual(report["profile"], task.COMPILE_ONLY_PROFILE)
        self.assertEqual(report["execution_profile"], task.COMPILE_LINK_PROFILE)
        records = list(prepare.walk_selected(
            "carla", sources["carla"], [""], prepare.Budget(prepare.LIMITS, 5),
            profile=task.COMPILE_LINK_PROFILE))
        paths = {row["path"] for row in records}
        self.assertNotIn(task.BINARY, paths)
        self.assertNotIn(task.RECEIPT, paths)
        self.assertIn(task.PROJECT + "/Binaries/LinuxArm64/keep.so", paths)
        old = prepare.base_receipt(sources, self.base / "baseline-old", prepare.LIMITS,
                                  task.COMPILE_ONLY_PROFILE)
        self.assertEqual(old["schema_version"], 2)
        self.assertNotIn("execution_profile", old)


if __name__ == "__main__":
    unittest.main()
