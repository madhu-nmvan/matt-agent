"""Build the `claude-code` E2B template once. Run from this directory:

    E2B_API_KEY=... python build.py
"""

from e2b import Template, default_build_logger
from template import template as claude_code_template

Template.build(
    claude_code_template,
    "claude-code",
    cpu_count=1,
    memory_mb=1024,
    on_build_logs=default_build_logger(),
)
