"""Helpers for normalized OpenAI tool schemas."""


def tool_spec(name, description, properties=None, required=None):
    schema = {"type": "object", "properties": properties or {}, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    return {"name": name, "description": description, "parameters": schema}


def openai_tool(spec):
    return {
        "type": "function",
        "function": {
            "name": spec["name"],
            "description": spec["description"],
            "parameters": spec.get("parameters") or {"type": "object", "properties": {}},
        },
    }


def convert_mcp_tool(tool):
    annotations = getattr(tool, "annotations", None)
    readonly = bool(
        getattr(annotations, "read_only_hint", False)
        or getattr(annotations, "readOnlyHint", False)
        or getattr(annotations, "readOnly", False)
    )
    schema = getattr(tool, "inputSchema", None)
    if schema is None:
        schema = getattr(tool, "input_schema", None)
    if not isinstance(schema, dict):
        schema = {"type": "object", "properties": {}}
    description = getattr(tool, "description", "") or ""
    annotations_danger = bool(
        getattr(annotations, "destructive_hint", False)
        or getattr(annotations, "destructiveHint", False)
    )
    return {
        "name": getattr(tool, "name", ""),
        "description": description[:1000],
        "schema": schema,
        "risk": "R3" if annotations_danger else ("R0" if readonly else "R2"),
    }
