"""Bounded declarative relocation proposal; never authorizes or evaluates MSBuild."""

from __future__ import annotations

from collections import Counter
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import time
import xml.etree.ElementTree as ET


HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "carla_closure_inventory", HERE / "inventory_private_ubt_metadata.py")
if SPEC is None or SPEC.loader is None:
    raise ValueError("adjacent metadata inventory is unavailable")
inventory = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(inventory)
private, task = inventory.private, inventory.task
SOURCE_ROOT = inventory.runner.PROJECT_ROOT / "third_party/unreal-engine"
PRIVATE_SOURCE = PurePosixPath("/output/private-ubt/source")
READONLY_PACKAGES = PurePosixPath("/task/private-ubt-packages")
SDK_SEEDS = (
    "/usr/share/dotnet/sdk/8.0.425/Sdks/Microsoft.NET.Sdk/Sdk/Sdk.props",
    "/usr/share/dotnet/sdk/8.0.425/Sdks/Microsoft.NET.Sdk/Sdk/Sdk.targets",
    "/usr/share/dotnet/sdk/8.0.425/PortableRuntimeIdentifierGraph.json",
)


def package_member_rows(union):
    members = {}
    for package in union["packages"]:
        for used in package["used_assets"]:
            if used.get("placeholder") is True:
                continue
            relative = package["path"] + "/" + used["path"]
            row = members.setdefault(relative, {
                "relative_path": relative,
                "original": str(private.PACKAGE_METADATA_ROOT / relative),
                "readonly": str(READONLY_PACKAGES / relative),
                "roles": [], "availability": "UNMEASURED", "bytes": None, "sha256": None,
            })
            row["roles"].append({key: used[key] for key in ("source_assets", "target", "role", "metadata")})
    return [members[key] for key in sorted(members)]


def package_seed_proposal():
    declaration = task.read_bytes(inventory.SOURCE_PATHS[private.ASSET_UNION_NAME])
    private.metadata_cohort(declaration)
    union = private.strict_json(declaration)
    members = package_member_rows(union)
    paths = [row["original"] for row in members]
    ancestors = sorted({str(parent) for path in paths for parent in PurePosixPath(path).parents
                        if str(parent) != "/"})
    relative_data = ("\n".join(row["relative_path"] for row in members) + "\n").encode()
    ancestor_data = ("\n".join(ancestors) + "\n").encode()
    placeholders = [dict(package=package["path"], **row) for package in union["packages"]
                    for row in package["used_assets"] if row.get("placeholder") is True]
    return {
        "schema_version": 1, "status": "DECLARED_PACKAGE_MEMBER_SEEDS_ONLY", "build_authorized": False,
        "copy_authorized": False, "declaration": private.ASSET_UNION_IDENTITY, "image_id": private.IMAGE_ID,
        "package_versions": len(union["packages"]),
        "listed_package_paths": sum(len(package["files"]) for package in union["packages"]),
        "used_role_records": sum(len(package["used_assets"]) for package in union["packages"]),
        "member_role_records": sum(len(row["roles"]) for row in members),
        "used_package_versions": len({row["relative_path"].split("/", 2)[0] + "/"
                                      + row["relative_path"].split("/", 2)[1] for row in members}),
        "placeholder_role_records": len(placeholders), "placeholder_roles": placeholders,
        "unique_members": len(members), "relative_path_list": private.identity(relative_data),
        "members": members, "ancestor_paths": ancestors, "ancestor_path_list": private.identity(ancestor_data),
        "future_request_inventory": {"ancestor_count": len(ancestors),
                                     "parent_HEAD_requests_before_after": 2 * len(ancestors),
                                     "member_HEAD_requests_before_after": 2 * len(members),
                                     "all_HEAD_requests": 2 * (len(ancestors) + len(members)),
                                     "member_copy_requests": len(members)},
        "future_bounds": {
            "seconds_shared": 120, "raw_bytes_shared": 160 * 1024**2,
            "metadata_bytes_shared": 16 * 1024**2, "payload_bytes_shared": 128 * 1024**2,
            "member_bytes": 8 * 1024**2, "physical_and_logical_entries_each": 16384,
            "PAX_bytes_each": 64 * 1024, "manifest_JSON_bytes": 4 * 1024**2,
            "HEAD_raw_bytes_each": 16 * 1024, "HEAD_decoded_stat_bytes_each": 8 * 1024,
        },
        "future_policy": {
            "actual_sizes_hashes_availability": "UNKNOWN",
            "symlink_or_special_ancestor_or_member": "REJECT_NO_FOLLOW",
            "parent_or_member_metadata_or_copy_hash_drift": "INCOMPLETE",
            "missing_or_oversize_or_budget_or_deadline": "INCOMPLETE_NO_RETRY_OR_RENEWAL",
            "new_import_or_member": "REQUIRE_NEW_REVIEWED_COHORT",
            "authority": "FRESH_NEVER_STARTED_PINNED_IMAGE_CONTAINER_WITH_NO_MOUNTS",
            "atomicity": "NOT_CLAIMED_EXTERNAL_PRIVILEGED_DAEMON_MUTATION_OUTSIDE_CLAIM",
        },
    }


def proposal():
    """Read only the 46 already frozen metadata files, then recheck their seals."""
    deadline = time.monotonic() + 120
    declaration = task.read_bytes(inventory.SOURCE_PATHS[private.ASSET_UNION_NAME])
    private.metadata_cohort(declaration)
    union = private.strict_json(declaration)
    total, sources, sdk, imports, assets = len(declaration), {}, [], [], []
    generated_xml, evaluation_forms = [], []
    if len(union["sources"]) > 256 or len(union["projects"]) > 64:
        raise ValueError("closure design fixed research count bound")

    def read(relative):
        nonlocal total
        if time.monotonic() >= deadline or task.relative_path(relative) != relative:
            raise ValueError("closure design path/deadline bound")
        with task.regular_file(SOURCE_ROOT / relative, task.MAX_JSON, owned=False) as (stream, _):
            data = stream.read(min(task.MAX_JSON, private.ASSET_RESEARCH_BYTES - total) + 1)
        total += len(data)
        if total > private.ASSET_RESEARCH_BYTES or not private.same(
                private.identity(data), union["sources"][relative]):
            raise ValueError("closure design frozen metadata drift/read bound: " + relative)
        return data

    def relocated(value):
        roots = (("/workspace/unreal-engine", str(PRIVATE_SOURCE)),
                 (str(private.PACKAGE_METADATA_ROOT), str(READONLY_PACKAGES)))
        for original, treated in roots:
            if value == original or value.startswith(original + "/"):
                return treated + value[len(original):]
        return None

    def json_path_fields(value, pointer=""):
        rows = []
        if type(value) is dict:
            for key, child in value.items():
                field = pointer + "/" + key.replace("~", "~0").replace("/", "~1")
                target = relocated(key)
                if target is not None:
                    rows.append({"pointer": field, "kind": "key", "original": key, "private": target})
                rows.extend(json_path_fields(child, field))
        elif type(value) is list:
            for index, child in enumerate(value):
                rows.extend(json_path_fields(child, pointer + "/" + str(index)))
        elif type(value) is str:
            target = relocated(value)
            if target is not None:
                rows.append({"pointer": pointer, "kind": "value", "original": value, "private": target})
        return rows

    for relative, expected in union["sources"].items():
        data = read(relative)
        sources[relative] = expected
        if relative.endswith((".csproj", ".props", ".targets")):
            if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
                raise ValueError("closure design XML entity/DTD")
            document = ET.fromstring(data)
            if document.tag.rsplit("}", 1)[-1] != "Project":
                raise ValueError("closure design Project root")
            for node_index, node in enumerate(document.iter()):
                tag = node.tag.rsplit("}", 1)[-1]
                if tag in ("Exec", "UsingTask", "Target") or any(
                        "$([" in text for text in [(node.text or ""), *node.attrib.values()]):
                    evaluation_forms.append({"source": relative, "node": node_index, "tag": tag,
                                             "attributes": dict(node.attrib),
                                             "text": (node.text or "").strip()[:4096],
                                             "status": "NOT_AUDITED_FOR_EVALUATION"})
                for name, value in node.attrib.items():
                    if "sdk" in name.lower():
                        sdk.append({"source": relative, "tag": tag, "attribute": name, "value": value,
                                    "status": "IMPLICIT_CLOSURE_UNFROZEN"})
                if tag == "Sdk":
                    sdk.append({"source": relative, "tag": tag, "attributes": dict(node.attrib),
                                "status": "IMPLICIT_CLOSURE_UNFROZEN"})
                if tag == "Import":
                    imports.append({"source": relative, "attributes": dict(node.attrib)})
                if ".nuget.g." in relative:
                    for key, value in [("text", (node.text or "").strip()), *node.attrib.items()]:
                        target = relocated(value)
                        if target is not None:
                            generated_xml.append({"source": relative, "node": node_index, "tag": tag,
                                                  "field": key, "original": value, "private": target,
                                                  "treated": "UNGENERATED_NO_IDENTITY"})
        elif relative.endswith("/project.assets.json"):
            value = private.strict_json(data)
            restore = value["project"]["restore"]
            assets.append({
                "path": relative, "original": expected,
                "treated": "UNGENERATED_NO_IDENTITY",
                "private_path": str(PRIVATE_SOURCE / relative),
                "original_project_path": restore["projectPath"],
                "private_project_path": str(PRIVATE_SOURCE / relative.removesuffix(
                    "/obj/project.assets.json") / PurePosixPath(restore["projectPath"]).name),
                "config_file_paths": restore.get("configFilePaths", []),
                "original_package_folders": value["packageFolders"],
                "private_package_folder": str(READONLY_PACKAGES) + "/",
                "relocate_project_edges": True,
                "sdk_graph_path": union["framework_graphs"],
                "exact_path_fields": json_path_fields(value),
            })
    for relative in sources:
        read(relative)

    listed = [package["path"] + "/" + path for package in union["packages"] for path in package["files"]]
    package_rows = package_member_rows(union)
    members = {row["relative_path"] for row in package_rows}
    path_data = ("\n".join(sorted(members)) + "\n").encode()
    rid_records = [dict(package=package["path"], **used)
                   for package in union["packages"] for used in package["used_assets"]
                   if used["role"] == "runtimeTargets"]
    items = []
    for item in union["source_items"]:
        operand = item["operand"].replace("\\", "/")
        literal = "$" not in operand and "%" not in operand and "*" not in operand and ";" not in operand
        row = {**item, "mapping": "UNEVALUATED"}
        if literal:
            normalized = os.path.normpath(str(PurePosixPath(item["source"]).parent / operand))
            if not normalized.startswith("../") and not PurePosixPath(normalized).is_absolute():
                row.update(original=str(PurePosixPath("/workspace/unreal-engine") / normalized),
                           private=str(PRIVATE_SOURCE / normalized),
                           mapping="LITERAL_CANDIDATE_UNMEASURED")
        items.append(row)
    result = {
        "schema_version": 1, "status": "CLOSURE_RELOCATION_PROPOSAL_ONLY", "build_authorized": False,
        "declaration": private.ASSET_UNION_IDENTITY, "image_id": private.IMAGE_ID,
        "research": {"files": len(sources), "projects": len(union["projects"]),
                     "bytes_including_declaration_and_revalidation": total,
                     "max_bytes": private.ASSET_RESEARCH_BYTES, "max_files": 256, "max_projects": 64},
        "metadata_sources": sources, "parent_edges": union["parent_edges"],
        "source_mapping": {"original_root": "/workspace/unreal-engine",
                           "private_root": str(PRIVATE_SOURCE), "same_relative_paths": True,
                           "implicit_default_items": "UNFROZEN",
                           "ambient_directory_build_and_nuget_inputs": "UNFROZEN",
                           "no_source_copy_or_glob_enumeration_performed": True},
        "sdk_declarations": sdk, "imports": imports, "source_items": items, "assets_relocations": assets,
        "unaudited_evaluation_forms": evaluation_forms,
        "generated_xml_relocations": generated_xml,
        "generated_import_relocation": {
            "original_NuGetPackageRoot": str(private.PACKAGE_METADATA_ROOT) + "/",
            "private_NuGetPackageRoot": str(READONLY_PACKAGES) + "/",
            "original_NuGetPackageFolders": str(private.PACKAGE_METADATA_ROOT) + "/",
            "private_NuGetPackageFolders": str(READONLY_PACKAGES) + "/",
            "ProjectAssetsFile": "$(MSBuildThisFileDirectory)project.assets.json",
            "package_imports": list(private.metadata_paths()),
            "treated_bytes": "UNGENERATED_NO_IDENTITY",
            "unknown_properties_imports_tasks": "REJECT_PENDING_REVIEW",
        },
        "package_member_proposal": {
            "package_versions": len(union["packages"]), "declared_paths": len(listed),
            "used_roles": sum(len(row["used_assets"]) for row in union["packages"]),
            "unique_used_members": len(members), "path_list": private.identity(path_data),
            "members": package_rows, "unlisted_members": "FORBIDDEN",
            "metadata_already_in_reviewed_copy_set": len(private.metadata_paths()),
            "additional_members": len(set(members) - set(private.PACKAGE_METADATA_FILES)),
            "copy_authorized": False, "proposed_file_cap_bytes": 8 * 1024**2,
            "proposed_shared_payload_cap_bytes": 128 * 1024**2,
            "actual_size_inventory_required": True, "overflow": "INCOMPLETE_NO_NEW_BUDGET",
        },
        "runtime_rid": {"role_records": len(rid_records),
                        "declared_rids": sorted({row["metadata"]["rid"] for row in rid_records}),
                        "records": rid_records, "selection": "UNRESOLVED_NO_HOST_ARCH_INFERENCE"},
        "sdk_seed_copy_proposal": {
            "paths": list(SDK_SEEDS), "members": len(SDK_SEEDS), "copy_authorized": False,
            "file_cap_bytes": 64 * 1024, "payload_cap_bytes": 192 * 1024,
            "source": "PINNED_IMAGE_STOPPED_COPY_ONLY",
            "purpose": "DECLARATIVE_IMPORT_AND_RID_DISCOVERY_ONLY",
            "new_imports": "REQUIRE_NEW_EXACT_REVIEWED_COHORT",
            "full_sdk_closure": False,
        },
        "unresolved_nuget_configuration": {
            "declared_path": "/root/.nuget/NuGet/NuGet.Config", "content_read_authorized": False,
            "no_restore_necessity": "UNESTABLISHED",
            "future_policy": "PROPOSE_MINIMAL_CREDENTIAL_FREE_PRIVATE_CONFIG_IF_REQUIRED",
        },
        "diagnostic_counts": dict(sorted(Counter(row["kind"] for row in union["diagnostics"]).items())),
        "future_evaluator": {
            "authorized": False, "engine": "/usr/share/dotnet/dotnet",
            "additional_controlled_invocations": 1, "derived_invocation_max_if_approved": 39,
            "argv": [
                "/usr/share/dotnet/dotnet", "msbuild", str(PRIVATE_SOURCE / private.PROJECT),
                "-nologo", "-maxcpucount:2", "-property:Configuration=Development",
                "-getProperty:MSBuildSDKsPath,MSBuildToolsPath,TargetFramework,RuntimeIdentifier,"
                "ProjectAssetsFile,NuGetPackageRoot",
                "-getItem:Compile,EmbeddedResource,Content,None,ReferencePath,Analyzer,ProjectReference",
            ],
            "cwd": str(PRIVATE_SOURCE), "environment": task.build_environment(),
            "preconditions": [
                "Independently sealed image MSBuild/SDK/resolver/runtime/assembly closure",
                "Audited exact imports/property functions and no unreviewed task/plugin evaluation",
                "Frozen explicit source namespace and independently sealed readonly packages",
                "Reviewed original/treated assets and generated-import byte identities",
                "Verified evaluation-only command support and exact fixed JSON output schema",
            ],
            "limits": "SAME_CPU2_MEMORY32GiB_PIDS512_4h_LOG128MiB_JSON4MiB_DERIVED16GiB",
            "currently_can_prove_closure": False,
        },
    }
    if len(json.dumps(result, sort_keys=True).encode()) > task.MAX_JSON:
        raise ValueError("closure design JSON bound")
    return result
