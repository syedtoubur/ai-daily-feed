"""The sections of a daily feed, in display order.

Why fixed sections: the user wants a feed organized by what they can act on
(a model to try, a tool to install, a technique to use), not by where it came from.
"""

SECTIONS: list[tuple[str, str, str]] = [
    # key,      title,                   what belongs here (shown to the LLM)
    ("models",  "New models",            "New or updated AI models from labs and API providers (closed or open)."),
    ("local",   "Free & local models",   "Open-weight models, quantized builds, and anything you can run free or on a normal PC."),
    ("tools",   "Tools & repos",         "New apps, libraries, frameworks, CLIs, MCP servers, and GitHub repos for building with AI."),
    ("agents",  "Using AI agents",       "Techniques, workflows, prompts and lessons for using coding agents and AI agents effectively."),
    ("papers",  "Research",              "Research papers and technical findings."),
    ("news",    "Industry news",         "Funding, policy, company moves and other news worth knowing."),
]

SECTION_KEYS = [key for key, _, _ in SECTIONS]
SECTION_TITLES = {key: title for key, title, _ in SECTIONS}
MAX_PER_SECTION = 8
