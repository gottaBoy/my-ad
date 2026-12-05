"""Selected real entry/factory/destructor bodies under bounded host GCC."""

import importlib.util
from pathlib import Path
import re
import tempfile
import unittest

from tests.test_carla_bridge_cpu_native import BUILD_FLAGS, GXX, NATIVE, native_command

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "entry_check", ROOT / "scripts/carla/check_compute_entry_patch.py")
C = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(C)


def enabled(text):
    for macro in (C.MACRO, C.L.MACRO, C.R.MACRO, C.H.WORKER_MACRO, C.H.MACRO, C.G.MACRO):
        text = C.H.adapter_branch(text, True, macro)
    return text


def fragments(treated):
    text = {name: enabled(value) for name, value in treated.items()}
    shader = text[C.R.SHADERS]
    resource = text[C.R.RESOURCES]
    rhi_resource = text[C.R.RHI_RESOURCES]
    bodies = [
        C.L.raw_function(text[C.RC], "FVulkanDevice* FVulkanDynamicRHI::GetCarlaComputeDevice("),
        C.L.raw_function(text[C.R.PIPELINE], "FVulkanPipelineStateCacheManager* FVulkanDevice::GetCarlaComputePipelineCache("),
        C.L.raw_function(shader, "FVulkanDevice* CarlaComputeResourceDevice("),
        C.L.raw_function(shader, "FVulkanDevice* FVulkanShader::CarlaResourceDevice("),
        C.L.raw_function(shader, "void FVulkanShader::CarlaExtractModules("),
        C.L.raw_function(shader, "void FVulkanShaderFactory::OnDeleteShader("),
        C.L.raw_function(shader, "void FVulkanShader::PurgeShaderModules("),
        C.L.raw_function(shader, "FVulkanShader::~FVulkanShader("),
        "FVulkanDevice* FVulkanShaderModule::Device = nullptr;",
        C.L.raw_function(shader, "FVulkanShaderModule::~FVulkanShaderModule("),
        "template<typename ShaderType>\n" +
        C.L.raw_function(shader, "ShaderType* FVulkanShaderFactory::CreateShader("),
        C.L.raw_function(shader, "FComputeShaderRHIRef FVulkanDynamicRHI::CarlaCreateComputeShader("),
        C.L.raw_function(shader, "void FVulkanShaderFactory::CarlaReleaseComputeCache("),
    ]
    binding = C.raw_method(rhi_resource, "\tvoid CarlaBindResource(")
    authority = next(line for line in rhi_resource.splitlines()
                     if "const carla_parent::ResourceLease<FDynamicRHI>& CarlaResourceAuthority()" in line)
    module = C.raw_class(resource, "class FVulkanShaderModule :")
    gpu_enum = re.search(r"enum class ECarlaGpuState \{[^}]+\};", text[C.L.DH])
    if not gpu_enum:
        raise AssertionError("actual lifecycle enum differs")
    return {
        "entry_resource_bind.inc": binding + "\n" + authority + "\n",
        "entry_shader_bind.inc": C.raw_method(resource, "\tvoid CarlaBindShaderOwner("),
        "entry_module.inc": module,
        "entry_gpu_enum.inc": gpu_enum.group() + "\n",
        "entry_bodies.inc": "\n".join(bodies),
    }


class ComputeEntryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not NATIVE:
            raise AssertionError("bounded Linux native support required")
        cls.original, cls.identities = C.read_inputs()
        cls.temp = tempfile.TemporaryDirectory(prefix="carla-entry-native-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.directory = Path(cls.temp.name)
        cls.base = C.apply_base(cls.directory, cls.original)
        C.apply_entry(cls.directory)
        cls.treated = {name: (cls.directory / name).read_text() for name in cls.original}
        C.check(cls.base, cls.treated)
        cls.canonical = C.L.read_canonical()
        for name, data in cls.canonical.items():
            (cls.directory / name).write_bytes(data)
        for name, text in fragments(cls.treated).items():
            (cls.directory / name).write_text(text)
        cls.binaries = []
        for mode, flags in (("normal", []), ("noexceptions", ["-fno-exceptions", "-fno-rtti"])):
            binary = cls.directory / mode
            result = native_command([
                GXX, *BUILD_FLAGS, *flags, "-Wno-unused-parameter",
                "-I", str(cls.directory), str(ROOT / "tests/carla_compute_entry_fixture.cpp"),
                "-o", str(binary),
            ], compile=True)
            if result.returncode or result.stdout or result.stderr:
                raise AssertionError(result.stdout + result.stderr)
            cls.binaries.append(binary)

    @classmethod
    def tearDownClass(cls):
        observed, identities = C.read_inputs()
        if observed != cls.original or identities != cls.identities:
            raise AssertionError("entry ORIGINAL drift")
        if C.L.read_canonical() != cls.canonical:
            raise AssertionError("entry canonical drift")

    def test_ready_published_and_failed_last_cleanup_with_returned_resource_lifetime(self):
        for binary in self.binaries:
            for case in ("normal", "failed"):
                with self.subTest(mode=binary.name, case=case):
                    run = native_command([str(binary), case])
                    self.assertEqual(0, run.returncode, run.stderr)
                    self.assertEqual("ENTRY_CPU_PASS\n", run.stdout)

    def test_early_partial_null_foreign_stale_wrong_thread_abandon_before_factory(self):
        for binary in self.binaries:
            for case in ("early", "partial", "null-device", "foreign", "stale", "wrong-thread", "abandoned"):
                with self.subTest(mode=binary.name, case=case):
                    run = native_command([str(binary), case])
                    self.assertEqual(90, run.returncode, run.stderr)
                    self.assertEqual("ENTRY_DENIAL_BEFORE_FACTORY\n", run.stdout)

    def test_real_service_worker_and_fallback_deny_before_owned_device_read(self):
        for binary in self.binaries:
            for case in ("backend", "fallback"):
                with self.subTest(mode=binary.name, case=case):
                    run = native_command([str(binary), case])
                    self.assertEqual(90, run.returncode, run.stderr)
                    self.assertEqual("ENTRY_DENIAL_BEFORE_FACTORY\n", run.stdout)

    def test_source_negatives_and_enabled_compile_block(self):
        C.check(self.base, self.treated)
        for old, new in (
            ("!Device || ", ""),
            ("Device->CarlaGpuState != FVulkanDevice::ECarlaGpuState::Ready", "false"),
            ("\tif (Lease.access() != this) { std::abort(); }", ""),
        ):
            changed = dict(self.treated)
            changed[C.RC] = changed[C.RC].replace(old, new, 1)
            with self.assertRaises(C.H.CheckError):
                C.check(self.base, changed)
        changed = dict(self.treated)
        identity = "\tif (Lease.access() != this) { std::abort(); }\n"
        changed[C.RC] = changed[C.RC].replace(identity, "", 1).replace(
            "\treturn Device;", identity + "\treturn Device;", 1)
        with self.assertRaises(C.H.CheckError):
            C.check(self.base, changed)
        block = self.treated[C.RC].split("#ifndef " + C.MACRO, 1)[1].split(
            "FVulkanDevice* FVulkanDynamicRHI::GetCarlaComputeDevice", 1)[0]
        source = self.directory / "entry_guard.cpp"
        source.write_text("#define " + C.MACRO + " 1\n#ifndef " + C.MACRO + block)
        result = native_command([GXX, *BUILD_FLAGS, "-c", str(source),
                                 "-o", str(self.directory / "guard.o")], compile=True)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("CARLA compute entry is unapplied:", result.stderr)

    def test_actual_inherited_empty_callback_and_separate_compute_creation_graph(self):
        evidence = C.producer_evidence(self.original)
        self.assertEqual("EMPTY_BASE_BODY", evidence["candidate_inherited_InitRHI"])
        self.assertEqual("EMPTY_BASE_BODY", evidence["SharedCode_inherited_InitRHI"])
        self.assertEqual("UNPROVED", evidence["prepublication_caller"])
        for path, old, new in (
            ("Engine/Source/Runtime/RenderCore/Public/Shader.h",
             "class FShaderMapResource : public FRenderResource",
             "class FShaderMapResource : public FRenderResource"),
            ("Engine/Source/Runtime/RenderCore/Private/ShaderResource.cpp",
             "case SF_Compute: RHIShader = RHICreateComputeShader", "case SF_Compute: RHIShader = DifferentFactory"),
        ):
            changed = dict(self.original)
            if "Public" in path:
                changed[path] = changed[path].replace(
                    new + ", public FDeferredCleanupInterface\n{\n",
                    new + ", public FDeferredCleanupInterface\n{\nvoid InitRHI();\n", 1)
            else:
                changed[path] = changed[path].replace(old, new, 1)
            self.assertNotEqual(changed[path], self.original[path])
            with self.assertRaises(C.H.CheckError):
                C.producer_evidence(changed)

    def test_old_getter_control_returns_partial_manager_without_readiness(self):
        with tempfile.TemporaryDirectory(prefix="carla-entry-old-control-") as folder:
            directory = Path(folder)
            for name, data in self.canonical.items():
                (directory / name).write_bytes(data)
            for name, text in fragments(self.base).items():
                (directory / name).write_text(text)
            for mode, flags in (("normal", []), ("noexceptions", ["-fno-exceptions", "-fno-rtti"])):
                binary = directory / mode
                build = native_command([
                    GXX, *BUILD_FLAGS, *flags, "-Wno-unused-parameter",
                    "-I", str(directory), str(ROOT / "tests/carla_compute_entry_fixture.cpp"),
                    "-o", str(binary),
                ], compile=True)
                self.assertEqual((0, "", ""), (build.returncode, build.stdout, build.stderr))
                for case in ("early", "partial", "null-device"):
                    run = native_command([str(binary), case])
                    self.assertEqual(92, run.returncode, run.stderr)
                    self.assertEqual("", run.stdout)
                run = native_command([str(binary), "normal"])
                self.assertEqual((0, "ENTRY_CPU_PASS\n", ""), (run.returncode, run.stdout, run.stderr))
