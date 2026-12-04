#!/usr/bin/env python3
"""Check the fixed producer lifetime receipts, never whole-program safety."""

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).absolute().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "producer_receipt_read_helpers", ROOT / "scripts/carla/check_bridge_source_audit.py")
_HELPERS = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_HELPERS)
ReadOnlyInputs = _HELPERS.ReadOnlyInputs
digest = _HELPERS.digest
exact_keys = _HELPERS.exact_keys
integer = _HELPERS.integer
require = _HELPERS.require
strict_json = _HELPERS.strict_json
text = _HELPERS.text
REVIEWED_UE_ROOT = Path("/home/my/workspace/autodrive/my-ad/third_party/unreal-engine")
REPORT = ROOT / "config/carla/producer-lifetime-evidence-20261204.json"
PREFIX = "Engine/Source/Runtime/"
MAX_TOTAL_BYTES = 32 * 1024**2
MAX_FILE_BYTES = 2 * 1024**2 - 1
MAX_REPORT_BYTES = 1024**2

# Exact reviewed scope. Core/Launch are NEW receipts, not extensions to the old
# SOURCE_AUDIT contract. Empty ranges still record a selected search input.
RANGES = {
    "RHI/Private/PipelineStateCache.cpp": {
        "pool": (374, 409), "pool_work": (600, 638),
        "pso_wait": (778, 836), "shader_ref": (890, 902),
        "cache_wait": (1491, 1557), "precache_register": (2018, 2063),
        "precache_launch": (2087, 2110), "precache_wait": (2114, 2151),
        "compile_parent": (2884, 2897), "compile_result": (2937, 2964),
        "compile_signal": (3089, 3119), "sync_create": (3214, 3259),
        "normal_register": (3261, 3327), "precache_create": (3940, 4000),
        "pso_shutdown": (4256, 4302),
    },
    "RHI/Private/DynamicRHI.cpp": {"rhi_exit": (423, 450)},
    "RHI/Public/DynamicRHI.h": {"global_dispatch": (1136, 1140)},
    "RHI/Private/RHICommandList.cpp": {
        "submit_chain": (1148, 1160), "submit_wait": (1254, 1274),
        "immediate_flush": (1329, 1351), "outstanding_wait": (1545, 1571),
    },
    "RenderCore/Private/RenderingThread.cpp": {
        "rhi_thread_join": (243, 252), "stop_begin": (709, 758),
        "render_thread_join": (759, 801), "config_switch": (803, 855),
        "render_flush": (1314, 1356),
    },
    "RenderCore/Private/ShaderPipelineCache.cpp": {
        "shader_io_wait": (594, 619), "shader_shutdown": (746, 753),
        "file_compute": (1121, 1137), "file_batch": (1486, 1510),
        "shader_flush": (1550, 1572), "shader_destructor": (1639, 1679),
        "next_precompile": (1681, 1705),
    },
    "Launch/Private/LaunchEngineLoop.cpp": {
        "launch_entry": (5003, 5012), "launch_predrain": (5126, 5136),
        "launch_render_shader": (5148, 5159),
        "launch_modules_pools": (5184, 5226),
    },
    "VulkanRHI/Private/VulkanPipeline.cpp": {
        "compute_wrapper": (423, 478), "shipping_wrapper": (817, 839),
        "pipeline_refs": (1094, 1129), "manager_destructor": (1190, 1227),
        "layout_lookup": (2632, 2647), "vulkan_entry": (3143, 3158),
        "map_access": (3160, 3207), "create_inputs": (3209, 3266),
        "create_consume": (3329, 3357), "pipeline_remove": (3359, 3367),
    },
    "VulkanRHI/Private/VulkanDevice.cpp": {
        "device_constructor": (211, 226), "device_destructor": (254, 261),
        "device_init": (1174, 1184), "manager_init": (1219, 1231),
        "cache_init": (1261, 1264), "destroy_start": (1288, 1334),
        "destroy_members": (1335, 1366), "destroy_tail": (1385, 1411),
    },
    "VulkanRHI/Private/VulkanRHI.cpp": {
        "rhi_constructor": (523, 559), "shutdown_resources": (603, 646),
        "shutdown_tail": (648, 678), "select_device": (829, 844),
        "rhi_init": (912, 924),
    },
    "Core/Public/Async/TaskGraphInterfaces.h": {"task_parent": (1200, 1223)},
    "Core/Public/Async/AsyncWork.h": {
        "async_work": (283, 332), "async_sync": (338, 351),
        "async_ensure": (421, 447), "async_done": (524, 555),
    },
    "VulkanRHI/Private/VulkanDevice.h": {
        "deferred_clear": (220, 228), "manager_getter": (483, 486),
        "raw_rhi": (620, 626),
    },
    "VulkanRHI/Public/VulkanDynamicRHI.h": {
        "device_getter": (265, 268), "raw_device": (302, 308),
    },
    "VulkanRHI/Private/VulkanResources.h": {
        "module_ref": (118, 171), "shader_device": (253, 279),
    },
    "VulkanRHI/Private/VulkanShaders.cpp": {
        "module_destructor": (257, 262), "module_create": (322, 347),
        "shader_destructor": (559, 583),
    },
    "VulkanRHI/Private/VulkanPipeline.h": {
        "manager_public": (492, 519), "cache_guards": (542, 590),
    },
    "VulkanRHI/Private/VulkanCommands.cpp": {},
    "VulkanRHI/Private/VulkanPipelineState.cpp": {"pipeline_bind": (580, 603)},
    "RHI/Public/RHIResources.h": {"returned_shader_ref": (1092, 1115)},
    "VulkanRHI/Private/VulkanMemory.cpp": {
        "deferred_enqueue": (4746, 4775), "deferred_destroy": (4833, 4877),
    },
    "Core/Private/HAL/ThreadingBase.cpp": {
        "pool_thread_join": (1119, 1135), "pool_destroy": (1255, 1298),
        "pool_allocate": (1392, 1395),
    },
}
SOURCES = tuple(PREFIX + name for name in RANGES)
RECEIPTS = {
    key: (PREFIX + path, start, end)
    for path, ranges in RANGES.items() for key, (start, end) in ranges.items()
}
BOUNDARIES = {
    "read_only": True, "default_off": True,
    "full_program_producer_coverage": False, "profile_enabled": False,
    "engine_integration": False, "engine_runtime_tested": False,
    "gpu_runtime_tested": False, "carla_runtime_accepted": False,
    "fault_reproduced": False,
}

# The graph is a reviewed receipt index, not an inferred runtime wait graph.
# Requiring every link prevents a partial drain from being presented as closure.
LINKS = {
    "call_return": (
        "RHICreateComputePipelineState", "result_assignment_and_checks",
        ("compile_result", "sync_create", "precache_create", "create_consume")),
    "result_signal": (
        "result_assignment_and_checks", "Pipeline_completion_event",
        ("compile_result", "compile_signal")),
    "event_drain": (
        "Pipeline_completion_event", "PipelineStateCache_WaitForAllTasks",
        ("pso_wait", "cache_wait", "precache_wait", "pso_shutdown")),
    "pool_finish": (
        "CompilePSO", "FAsyncTaskBase_IsDone_or_EnsureCompletion",
        ("precache_create", "pool_work", "async_work", "async_sync",
         "async_ensure", "async_done", "pso_wait")),
    "pool_destroy": (
        "PipelineStateCache_WaitForAllTasks", "PSO_pool_thread_join",
        ("pso_shutdown", "pool", "pool_allocate", "pool_destroy", "pool_thread_join")),
    "launch_stop": (
        "FEngineLoop_Exit", "RHIExit",
        ("launch_entry", "launch_predrain", "launch_render_shader",
         "launch_modules_pools")),
    "render_join": (
        "ShutdownRenderingThread", "render_and_RHI_thread_completion",
        ("config_switch", "stop_begin", "render_thread_join", "rhi_thread_join",
         "render_flush")),
    "shader_stop": (
        "FShaderPipelineCache_Shutdown", "shader_scheduling_and_IO_cleanup",
        ("shader_shutdown", "shader_destructor", "shader_flush",
         "shader_io_wait", "next_precompile")),
    "rhi_delete": (
        "RHIExit", "delete_GDynamicRHI",
        ("rhi_exit", "pso_shutdown", "immediate_flush", "submit_wait")),
    "device_delete": (
        "FVulkanDynamicRHI_Shutdown", "delete_Device",
        ("shutdown_resources", "shutdown_tail", "destroy_start",
         "destroy_members", "destroy_tail", "manager_destructor")),
}

# Per-path classifications are intentionally fixed and never say FULL or SAFE.
PATHS = {
    "normal_sync": ("SERIAL_CALLER_ONLY", ("sync_create", "normal_register", "vulkan_entry"),
                    ("call_return", "rhi_delete")),
    "normal_async": ("REGISTERED_DRAIN_ORDER", ("normal_register", "compile_parent", "compile_result", "compile_signal", "task_parent"),
                     ("call_return", "result_signal", "event_drain", "rhi_delete")),
    "file_cache": ("REGISTERED_DRAIN_ORDER", ("file_compute", "file_batch", "normal_register", "compile_signal"),
                   ("call_return", "result_signal", "event_drain", "shader_stop", "rhi_delete")),
    "precache_graph": ("REGISTERED_DRAIN_ORDER", ("precache_register", "precache_launch", "precache_create", "compile_signal", "precache_wait"),
                       ("call_return", "result_signal", "event_drain", "rhi_delete")),
    "precache_pool": ("REGISTERED_DRAIN_ORDER", ("precache_create", "pool_work", "pso_wait", "precache_wait"),
                      ("call_return", "result_signal", "pool_finish", "pool_destroy", "rhi_delete")),
    "precache_sync": ("SERIAL_CALLER_ONLY", ("precache_create", "precache_register", "precache_launch"),
                      ("call_return", "rhi_delete")),
    "direct_rhi": ("UNPROVED", ("global_dispatch", "vulkan_entry", "raw_device", "rhi_exit"),
                   ("rhi_delete",)),
    "direct_manager": ("UNPROVED", ("manager_public", "manager_getter", "device_getter", "map_access", "create_inputs"),
                       ("device_delete",)),
    "threaded_exit": ("THREAD_JOIN_AND_REGISTERED_DRAIN_ORDER", ("launch_predrain", "launch_render_shader", "launch_modules_pools", "stop_begin", "render_thread_join"),
                      ("launch_stop", "render_join", "shader_stop", "rhi_delete", "device_delete")),
    "no_thread": ("SERIAL_CALLER_ONLY", ("stop_begin", "sync_create", "render_flush", "rhi_exit"),
                  ("rhi_delete",)),
    "config_switch": ("TEMPORARY_THREAD_STOP", ("config_switch", "stop_begin", "render_thread_join"),
                      ("render_join",)),
    "rhi_exit": ("REGISTERED_DRAIN_ORDER", ("rhi_exit", "pso_shutdown", "submit_chain", "submit_wait", "outstanding_wait"),
                 ("event_drain", "pool_destroy", "rhi_delete", "device_delete")),
    "direct_destroy": ("UNPROVED", ("device_destructor", "destroy_start", "destroy_members", "destroy_tail", "raw_rhi"),
                       ("device_delete",)),
    "partial_init": ("UNPROVED", ("rhi_constructor", "select_device", "rhi_init", "device_constructor", "device_init", "manager_init", "cache_init", "device_destructor", "destroy_start"),
                     ("device_delete",)),
    "returned_refs": ("NOT_AN_OWNER_LEASE", ("shader_ref", "returned_shader_ref", "module_ref", "shader_device", "module_destructor", "shader_destructor", "pipeline_refs", "pipeline_remove", "pipeline_bind", "deferred_enqueue", "deferred_destroy", "deferred_clear", "cache_guards", "layout_lookup"),
                      ("device_delete",)),
}
UNKNOWNS = (
    "external_owner_barrier", "producer_close_and_enrollment",
    "application_plugin_quiescence", "direct_destroy_and_partial_init",
    "returned_reference_tail", "callback_and_lock_closure", "target_and_runtime",
)


def checked_refs(value, expected, context):
    require(type(value) is list and value == list(expected),
            f"{context}: required reviewed links/receipts differ")


def validate_report(data):
    report = strict_json(data)
    exact_keys(report, ("schema_version", "audit_kind", "coverage", "bridge",
                        "scope", "source_files", "receipts", "closure_links",
                        "paths", "unknowns", "conclusion"), "report")
    integer(report["schema_version"], 1, 1, "schema_version")
    require(report["audit_kind"] == "producer-lifetime-20261204"
            and report["coverage"] == "PARTIAL"
            and report["bridge"] == "NOT_IMPLEMENTED"
            and report["conclusion"] == "STATIC_REVIEW_ONLY",
            "fixed report classification differs")
    exact_keys(report["scope"], BOUNDARIES, "scope")
    require(all(type(report["scope"][key]) is bool
                and report["scope"][key] is expected
                for key, expected in BOUNDARIES.items()), "scope boundary differs")
    require(type(report["source_files"]) is list
            and len(report["source_files"]) == len(SOURCES) <= 32,
            "fixed source file count differs")
    for item, path in zip(report["source_files"], SOURCES):
        exact_keys(item, ("path", "bytes", "sha256"), "source_file")
        require(item["path"] == path, "reviewed source path/order differs")
        integer(item["bytes"], 1, MAX_FILE_BYTES, "source bytes")
        digest(item["sha256"], "source sha256")
    require(sum(item["bytes"] for item in report["source_files"]) <= MAX_TOTAL_BYTES,
            "total source byte budget exceeded")
    exact_keys(report["receipts"], RECEIPTS, "receipts")
    for key, (path, start, end) in RECEIPTS.items():
        item = report["receipts"][key]
        exact_keys(item, ("path", "line_start", "line_end", "sha256"), key)
        require(item["path"] == path and type(item["line_start"]) is int
                and type(item["line_end"]) is int
                and item["line_start"] == start and item["line_end"] == end,
                f"{key}: reviewed range differs")
        digest(item["sha256"], key)
    exact_keys(report["closure_links"], LINKS, "closure_links")
    for key, (source, target, refs) in LINKS.items():
        link = report["closure_links"][key]
        exact_keys(link, ("from", "to", "source_refs"), key)
        require(link["from"] == source and link["to"] == target,
                f"{key}: closure endpoints differ")
        checked_refs(link["source_refs"], refs, key)
    exact_keys(report["paths"], PATHS, "paths")
    for key, (status, refs, links) in PATHS.items():
        row = report["paths"][key]
        exact_keys(row, ("status", "entry", "before_object_access",
                         "parent_completion", "exit_exclusion", "remaining",
                         "source_refs", "closure_links"), key)
        require(row["status"] == status, f"{key}: overclaimed path status")
        for field in ("entry", "before_object_access", "parent_completion",
                      "exit_exclusion", "remaining"):
            text(row[field], f"{key}.{field}", 2400)
        checked_refs(row["source_refs"], refs, key)
        checked_refs(row["closure_links"], links, key)
    exact_keys(report["unknowns"], UNKNOWNS, "unknowns")
    for key, item in report["unknowns"].items():
        exact_keys(item, ("status", "required_evidence"), key)
        require(item["status"] == "UNPROVED", f"{key}: unknown cleared")
        text(item["required_evidence"], key, 2400)
    return report


def verify_evidence(ue_root=REVIEWED_UE_ROOT, report_path=REPORT):
    """Explicit paths are for inert unit fixtures; the CLI has no root override."""
    inputs = ReadOnlyInputs()
    report = validate_report(inputs.read(report_path, MAX_REPORT_BYTES))
    sources = {}
    for item in report["source_files"]:
        data = inputs.read(Path(ue_root) / item["path"], MAX_FILE_BYTES)
        require(len(data) == item["bytes"]
                and hashlib.sha256(data).hexdigest() == item["sha256"],
                f"source identity differs: {item['path']}")
        sources[item["path"]] = data.splitlines(keepends=True)
    for key, item in report["receipts"].items():
        lines = sources[item["path"]]
        start, end = item["line_start"], item["line_end"]
        require(1 <= start <= end <= len(lines) and end - start < 120,
                f"{key}: source range does not exist")
        require(hashlib.sha256(b"".join(lines[start - 1:end])).hexdigest()
                == item["sha256"], f"{key}: range identity differs")
    inputs.recheck()
    return {
        "status": "PRODUCER_LIFETIME_EVIDENCE_VERIFIED", "coverage": "PARTIAL",
        "bridge": "NOT_IMPLEMENTED", "verified_files": len(sources),
        "verified_source_bytes": sum(item["bytes"] for item in report["source_files"]),
        "verified_ranges": len(RECEIPTS), "verified_paths": len(PATHS),
        "verified_closure_links": len(LINKS), "revision_checked": False,
        **BOUNDARIES,
    }


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    try:
        result = verify_evidence()
        code = 0
    except (ValueError, OSError) as error:
        result = {
            "status": "PRODUCER_LIFETIME_EVIDENCE_FAILED", "coverage": "PARTIAL",
            "bridge": "NOT_IMPLEMENTED", "error": str(error),
            "revision_checked": False, **BOUNDARIES,
        }
        code = 2
    print(json.dumps(result, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
