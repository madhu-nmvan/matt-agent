"""Build the `claude-code` E2B template. Run from this directory:

    E2B_API_KEY=... python build.py

Set E2B_TEMPLATE to build under another name (e.g. to try changes without touching the live one).
"""

import os

from e2b import Template, default_build_logger
from template import template as claude_code_template

Template.build(
    claude_code_template,
    os.environ.get("E2B_TEMPLATE", "madhu-vankudothu-claude-code"),
    cpu_count=1,
    memory_mb=1024,
    on_build_logs=default_build_logger(),
)
