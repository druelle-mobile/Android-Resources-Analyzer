"""
Parser for files in assets/ directories.
Assets are loaded by path, not through R references: their usages are found
in Phase 2 by looking for their path in strings of the code and resources.
"""

import os
from pathlib import Path

from models.resource import (
    ProjectIndex,
    ResourceCategory,
    ResourceDefinition,
    ResourceEntry,
    ResourceLocation,
)
from utils.helpers import find_all_files, find_asset_dirs, relative_path


def parse_all_assets(project_root: str, index: ProjectIndex):
    """
    Index all files in assets/ directories. Asset names are their path within
    assets/, with forward slashes (e.g. "fonts/custom.ttf").
    """
    for asset_dir in find_asset_dirs(project_root):
        for full_path in find_all_files(asset_dir):
            if os.path.basename(full_path).startswith("."):
                continue
            name = relative_path(full_path, asset_dir)
            rel_path = relative_path(full_path, project_root)
            index.add(ResourceEntry(
                name=name,
                category=ResourceCategory.ASSET,
                resource_type="asset",
                location=ResourceLocation(rel_path),
                file_path=rel_path,
                file_extension=Path(full_path).suffix.lower(),
                metadata={"asset_path": name, "file_size": os.path.getsize(full_path)},
                definitions=[ResourceDefinition(rel_path, "file")],
            ))
