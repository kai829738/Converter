import html
import json
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone

import gdown
import gradio as gr
import markdown
import pymupdf
from PIL import Image
from pdf2docx import Converter
from weasyprint import HTML

# Streamlined Categories for Free Tier Performance
CATEGORY_MAP = {
    "Images": ["png", "jpg", "jpeg", "webp", "bmp", "tiff", "tif", "gif", "ico"],
    "Audio": ["mp3", "wav", "aac", "flac", "ogg", "m4a", "wma", "opus"],
    "Documents": ["pdf", "docx", "doc", "rtf", "odt", "txt"],
}

# Streamlined Target Options (Restored Document Formats)
FORMAT_OPTIONS = {
    "Images": ["png", "jpg", "jpeg", "webp", "bmp", "tiff", "tif", "gif", "ico"],
    "Audio": ["mp3", "wav", "aac", "flac", "ogg", "m4a", "wma", "opus"],
    "Documents": ["pdf", "docx", "doc", "txt", "rtf", "odt"],
}

css = """
body, .gradio-container {
    background-color: #121316 !important;
    color: #e2e2e2 !important;
    font-family: 'Inter', sans-serif !important;
}
.main-box {
    background-color: #1a1b1e;
    border-radius: 12px;
    padding: 2rem;
    max-width: 850px;
    margin: 0 auto;
    border: 1px solid #2e3035;
}
.controls-box {
    background-color: #141518;
    border-radius: 10px;
    padding: 1.1rem 1.25rem;
    margin-bottom: 1rem;
    border: 1px solid #2e3035;
}
.convert-btn {
    background-color: #dc3545 !important;
    color: white !important;
    border: none !important;
    font-weight: bold !important;
    padding: 12px 24px !important;
    font-size: 15px !important;
}
.convert-btn:hover {
    background-color: #bb2d3b !important;
}
.download-btn {
    background-color: #198754 !important;
    color: white !important;
    border: none !important;
    font-weight: bold !important;
    padding: 12px 24px !important;
    font-size: 15px !important;
}
.download-btn:hover {
    background-color: #157347 !important;
}
.badge-container {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-top: 15px;
}
.badge {
    background-color: #25262b;
    padding: 5px 10px;
    border-radius: 6px;
    font-size: 11px;
    font-weight: bold;
    color: #adb5bd;
    border: 1px solid #343a40;
}
.tabs {
    max-width: 880px;
    margin: 0 auto;
}
"""


def get_file_path(file_obj):
    if isinstance(file_obj, str):
        return file_obj
    if hasattr(file_obj, "name"):
        return file_obj.name
    if isinstance(file_obj, dict) and "path" in file_obj:
        return file_obj["path"]
    return str(file_obj)


# ==========================================
# TAB 1: UNIVERSAL MEDIA CONVERTER LOGIC
# ==========================================
def detect_file_info(uploaded_files):
    if not uploaded_files:
        return (
            gr.update(value="Images"),
            gr.update(choices=FORMAT_OPTIONS["Images"], value="jpg"),
            "ℹ️ Upload a file to trigger auto-detection.",
        )

    first_file = uploaded_files[0]
    filename = os.path.basename(get_file_path(first_file))
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

    detected_category = "Images"
    for category, extensions in CATEGORY_MAP.items():
        if ext in extensions:
            detected_category = category
            break

    choices = FORMAT_OPTIONS.get(detected_category, CATEGORY_MAP.get(detected_category, ["jpg"]))
    if ext in choices:
        choices = [choice for choice in choices if choice != ext]

    default_target = choices[0] if choices else ""
    status_msg = (
        f"⚡ **Detected**: `{filename}` (Type: **{ext.upper()}**) "
        f"➔ Set to **{detected_category}** converter."
    )
    return gr.update(value=detected_category), gr.update(choices=choices, value=default_target), status_msg


def update_choices_for_category(category):
    choices = FORMAT_OPTIONS.get(category, CATEGORY_MAP.get(category, ["jpg"]))
    return gr.update(choices=choices, value=choices[0] if choices else "")


def process_file(local_files, drive_id, category, output_ext):
    input_paths = []
    status_log = ""
    is_temp_download = False

    if local_files:
        input_paths = [get_file_path(file_obj) for file_obj in local_files]
        status_log += f"📥 Using {len(input_paths)} local file(s)...\n"

    if drive_id:
        status_log += "📥 Downloading from Google Drive...\n"
        try:
            drive_path = gdown.download(id=drive_id, quiet=False)
            if drive_path and os.path.exists(drive_path):
                input_paths.append(drive_path)
                is_temp_download = True
            else:
                return "❌ Download failed. Check ID and sharing permissions.", gr.update(visible=False)
        except Exception as exc:
            return f"❌ Download error: {exc}", gr.update(visible=False)

    if not input_paths:
        return "⚠️ Please upload a file or supply a Google Drive ID.", gr.update(visible=False)

    if not output_ext:
        return "⚠️ Please select a target output format.", gr.update(visible=False)

    output_ext = output_ext.strip().replace(".", "").lower()
    input_path = input_paths[0]
    input_ext = input_path.rsplit(".", 1)[-1].lower() if "." in input_path else ""
    base_name = os.path.splitext(os.path.basename(input_path))[0]

    final_filename = f"{base_name}_converted.{output_ext}"
    status_log += f"⏳ Running {category} conversion ({input_ext.upper()} ➔ {output_ext.upper()})...\n"

    try:
        # 1. AUDIO
        if category == "Audio":
            command = ["ffmpeg", "-i", input_path, "-vn", final_filename, "-y", "-loglevel", "error"]
            subprocess.run(command, check=True)
            status_log += "✅ Audio converted successfully via FFmpeg.\n"

        # 2. IMAGES
        elif category == "Images":
            image = Image.open(input_path)
            if output_ext in ["jpg", "jpeg"] and image.mode in ("RGBA", "P"):
                image = image.convert("RGB")

            if output_ext == "ico":
                image = image.convert("RGBA")
                width, height = image.size
                max_dim = max(width, height)
                square_img = Image.new("RGBA", (max_dim, max_dim), (255, 255, 255, 0))
                square_img.paste(image, ((max_dim - width) // 2, (max_dim - height) // 2))
                square_img.save(
                    final_filename,
                    format="ICO",
                    sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
                )
            else:
                image.save(final_filename)
            status_log += f"✅ Image converted to {output_ext.upper()} via Pillow.\n"

        # 3. DOCUMENTS
        elif category == "Documents":
            if input_ext == "pdf" and output_ext in ["doc", "docx"]:
                cv = Converter(input_path)
                cv.convert(final_filename)
                cv.close()
                status_log += "✅ PDF converted to Word.\n"
            elif input_ext == "pdf" and output_ext == "txt":
                pdf_doc = pymupdf.open(input_path)
                with open(final_filename, "w", encoding="utf-8") as output_file:
                    for page in pdf_doc:
                        output_file.write(page.get_text() + "\n--- PAGE BREAK ---\n")
                pdf_doc.close()
                status_log += "✅ PDF text extracted successfully.\n"
            else:
                out_dir = os.path.abspath(".")
                subprocess.run(
                    ["libreoffice", "--headless", "--convert-to", output_ext, input_path, "--outdir", out_dir],
                    check=True,
                )
                lo_file = os.path.join(out_dir, f"{base_name}.{output_ext}")
                if os.path.exists(lo_file) and lo_file != final_filename:
                    shutil.move(lo_file, final_filename)
                status_log += f"✅ Document converted to {output_ext.upper()}.\n"

    except Exception as exc:
        status_log += f"❌ Conversion Error: {exc}\n"
        return status_log, gr.update(visible=False)
    finally:
        if is_temp_download and "drive_path" in locals() and os.path.exists(drive_path):
            try:
                os.remove(drive_path)
            except OSError:
                pass

    if os.path.exists(final_filename):
        return status_log, gr.update(value=final_filename, visible=True)

    return status_log, gr.update(visible=False)


# ==========================================
# TAB 2: JSONL TRACE TO PDF LOGIC
# ==========================================
def format_timestamp(ts):
    if isinstance(ts, (int, float)):
        sec = ts / 1000.0 if ts > 1e11 else float(ts)
        dt = datetime.fromtimestamp(sec, tz=timezone.utc)
        return dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    return str(ts) if ts else ""


def render_markdown(text):
    if not text:
        return ""
    if not isinstance(text, str):
        text = json.dumps(text, indent=2, ensure_ascii=False)
    return markdown.markdown(
        text,
        extensions=["fenced_code", "tables", "nl2br", "sane_lists"],
    )


def convert_jsonl_to_pdf(jsonl_file, thinking_mode, dark_mode, active_branch_only):
    if not jsonl_file:
        return "⚠️ Please upload a .jsonl file first.", gr.update(visible=False)

    input_file = get_file_path(jsonl_file)
    base_name = os.path.splitext(os.path.basename(input_file))[0]
    output_pdf = os.path.join(tempfile.gettempdir(), f"{base_name}.pdf")

    status_log = (
        f"📥 Loaded `{os.path.basename(input_file)}`\n"
        f"⚙️ Settings: THINKING_MODE={thinking_mode} | DARK_MODE={dark_mode} | ACTIVE_BRANCH_ONLY={active_branch_only}\n"
    )

    try:
        # 2. Parse JSONL records
        session_name = base_name
        curr_node = None
        all_messages = []
        msg_by_id = {}

        with open(input_file, "r", encoding="utf-8") as f:
            for line_num, line in enumerate(f, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError as je:
                    return f"❌ JSON parse error on line {line_num}: {je}", gr.update(visible=False)

                rec_type = rec.get("type")

                if rec_type == "session":
                    session_name = rec.get("name") or session_name
                    curr_node = rec.get("currNode")
                elif rec_type == "message" and isinstance(rec.get("message"), dict):
                    msg = rec["message"]
                    all_messages.append(msg)
                    if msg.get("id"):
                        msg_by_id[msg["id"]] = msg
                elif "role" in rec:
                    # Fallback for standard flat chat JSONL files
                    all_messages.append(rec)

        # Reconstruct active conversation branch if currNode is present
        if active_branch_only and curr_node and curr_node in msg_by_id:
            ordered_messages = []
            seen = set()
            node_id = curr_node
            while node_id and node_id in msg_by_id and node_id not in seen:
                seen.add(node_id)
                node = msg_by_id[node_id]
                ordered_messages.append(node)
                node_id = node.get("parent")
            ordered_messages.reverse()
        else:
            ordered_messages = all_messages

        # 3. Build HTML message blocks
        blocks_html = []
        for msg in ordered_messages:
            role = (msg.get("role") or "unknown").lower()
            content = msg.get("content") or ""
            reasoning = msg.get("reasoningContent") or ""
            extras = msg.get("extra") or []

            # Skip empty root/system nodes
            if msg.get("type") == "root" or (role == "system" and not str(content).strip()):
                continue

            ts_str = format_timestamp(msg.get("timestamp"))
            model_name = msg.get("model") or ""

            if role == "user":
                role_class = "user"
                role_label = "&#9679; User"
            elif role == "assistant":
                role_class = "assistant"
                role_label = "&#9670; Assistant"
            else:
                role_class = "system"
                role_label = html.escape(role.title())

            meta_parts = [f'<span class="role-label {role_class}-label">{role_label}</span>']
            if role == "user" and ts_str:
                meta_parts.append(f'<span class="timestamp">{html.escape(ts_str)}</span>')

            header_html = f'<div class="msg-header">{"".join(meta_parts)}</div>'

            sub_meta = []
            if model_name:
                sub_meta.append(f'<div class="model-pill">{html.escape(model_name)}</div>')
            if role != "user" and ts_str:
                sub_meta.append(f'<div class="timestamp sub-ts">{html.escape(ts_str)}</div>')
            sub_meta_html = "".join(sub_meta)

            # Thinking block
            thinking_html = ""
            if reasoning and thinking_mode != "hide":
                if thinking_mode == "preview":
                    snippet = " ".join(str(reasoning).split())
                    if len(snippet) > 95:
                        snippet = snippet[:95] + "..."
                    thinking_html = f"""
                    <div class="thinking-box preview">
                        <span class="thinking-badge">Thinking</span>
                        <span class="thinking-preview">{html.escape(snippet)}</span>
                    </div>
                    """
                elif thinking_mode == "full":
                    thinking_html = f"""
                    <div class="thinking-box full">
                        <div class="thinking-badge-row"><span class="thinking-badge">Thinking</span></div>
                        <div class="thinking-body">{render_markdown(reasoning)}</div>
                    </div>
                    """

            # Attachments / extra items (if any)
            extra_html = ""
            if isinstance(extras, list) and extras:
                chips = []
                for item in extras:
                    if isinstance(item, dict):
                        label = item.get("name") or item.get("filename") or item.get("type") or "Attachment"
                        chips.append(f'<span class="extra-chip">{html.escape(str(label))}</span>')
                if chips:
                    extra_html = f'<div class="extras">{"".join(chips)}</div>'

            body_html = render_markdown(content)

            blocks_html.append(f"""
            <div class="message {role_class}">
                {header_html}
                {sub_meta_html}
                {thinking_html}
                {extra_html}
                <div class="msg-body">{body_html}</div>
            </div>
            """)

        # 4. Theme colors
        if dark_mode:
            c = {
                "bg": "#0d1117", "text": "#e6edf3", "muted": "#8b949e",
                "border": "#30363d", "header_bg": "#111622",
                "user_bg": "#111827", "user_accent": "#3b82f6",
                "asst_bg": "#191412", "asst_accent": "#ea580c",
                "sys_bg": "#161b22", "sys_accent": "#6e7681",
                "pill_bg": "#1f2937", "pill_text": "#cbd5e1",
                "think_bg": "#161b22", "think_badge_bg": "#262c36",
                "code_bg": "#090d13", "inline_code_bg": "#1f2937",
            }
        else:
            c = {
                "bg": "#ffffff", "text": "#1f2328", "muted": "#656d76",
                "border": "#d0d7de", "header_bg": "#f6f8fa",
                "user_bg": "#f0f6ff", "user_accent": "#2563eb",
                "asst_bg": "#fff7ed", "asst_accent": "#ea580c",
                "sys_bg": "#f6f8fa", "sys_accent": "#6e7681",
                "pill_bg": "#eaeef2", "pill_text": "#24292f",
                "think_bg": "#f6f8fa", "think_badge_bg": "#e2e8f0",
                "code_bg": "#f6f8fa", "inline_code_bg": "#eff1f3",
            }

        html_doc = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  @page {{
    size: A4;
    margin: 12mm;
    background-color: {c['bg']};
    @bottom-right {{
      content: "Page " counter(page) " of " counter(pages);
      color: {c['muted']};
      font-family: "DejaVu Sans", sans-serif;
      font-size: 8pt;
    }}
  }}

  body {{
    margin: 0;
    padding: 0;
    background-color: {c['bg']};
    color: {c['text']};
    font-family: "DejaVu Sans", sans-serif;
    font-size: 9.5pt;
    line-height: 1.55;
  }}

  .top-bar {{
    background-color: {c['header_bg']};
    border: 1px solid {c['border']};
    border-radius: 6px;
    padding: 10px 14px;
    margin-bottom: 14px;
  }}

  .top-title {{
    font-size: 12pt;
    font-weight: 700;
    color: {c['text']};
  }}

  .top-sub {{
    font-size: 8.5pt;
    color: {c['muted']};
    margin-top: 2px;
  }}

  .message {{
    padding: 12px 14px;
    margin-bottom: 10px;
    border-radius: 4px;
    border-left: 3.5px solid {c['sys_accent']};
    background-color: {c['sys_bg']};
  }}

  .message.user {{
    border-left-color: {c['user_accent']};
    background-color: {c['user_bg']};
  }}

  .message.assistant {{
    border-left-color: {c['asst_accent']};
    background-color: {c['asst_bg']};
  }}

  .msg-header {{
    margin-bottom: 4px;
    page-break-after: avoid;
  }}

  .role-label {{
    font-weight: 700;
    font-size: 9.5pt;
    margin-right: 8px;
  }}

  .user-label {{ color: {c['user_accent']}; }}
  .assistant-label {{ color: {c['asst_accent']}; }}

  .timestamp {{
    font-family: "DejaVu Sans Mono", monospace;
    font-size: 8pt;
    color: {c['muted']};
  }}

  .sub-ts {{
    margin: 4px 0 8px 0;
  }}

  .model-pill {{
    display: inline-block;
    font-family: "DejaVu Sans Mono", monospace;
    font-size: 7.8pt;
    background-color: {c['pill_bg']};
    color: {c['pill_text']};
    border: 1px solid {c['border']};
    border-radius: 4px;
    padding: 2px 7px;
    margin-top: 4px;
    word-break: break-all;
  }}

  .thinking-box {{
    background-color: {c['think_bg']};
    border: 1px solid {c['border']};
    border-radius: 6px;
    padding: 6px 10px;
    margin: 8px 0 10px 0;
    font-size: 8.5pt;
    color: {c['muted']};
  }}

  .thinking-badge {{
    display: inline-block;
    background-color: {c['think_badge_bg']};
    color: {c['pill_text']};
    border: 1px solid {c['border']};
    border-radius: 4px;
    padding: 1px 6px;
    font-size: 7.8pt;
    font-weight: 600;
    margin-right: 6px;
  }}

  .thinking-preview {{
    font-style: italic;
  }}

  .thinking-body {{
    margin-top: 6px;
    font-size: 8.3pt;
  }}

  .extras {{
    margin: 6px 0;
  }}

  .extra-chip {{
    display: inline-block;
    font-size: 7.8pt;
    background-color: {c['pill_bg']};
    border: 1px solid {c['border']};
    border-radius: 4px;
    padding: 2px 6px;
    margin-right: 5px;
    color: {c['pill_text']};
  }}

  .msg-body p {{
    margin: 0 0 8px 0;
  }}
  .msg-body p:last-child {{
    margin-bottom: 0;
  }}

  .msg-body ul, .msg-body ol {{
    margin: 4px 0 8px 18px;
    padding: 0;
  }}

  .msg-body h1, .msg-body h2, .msg-body h3 {{
    margin: 10px 0 6px 0;
    page-break-after: avoid;
  }}

  .msg-body pre {{
    background-color: {c['code_bg']};
    border: 1px solid {c['border']};
    border-radius: 5px;
    padding: 8px 10px;
    font-family: "DejaVu Sans Mono", monospace;
    font-size: 8pt;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    margin: 8px 0;
  }}

  .msg-body code {{
    font-family: "DejaVu Sans Mono", monospace;
    font-size: 8.3pt;
    background-color: {c['inline_code_bg']};
    padding: 1px 4px;
    border-radius: 3px;
  }}

  .msg-body pre code {{
    background-color: transparent;
    padding: 0;
  }}

  .msg-body table {{
    border-collapse: collapse;
    width: 100%;
    margin: 8px 0;
    font-size: 8.5pt;
  }}

  .msg-body th, .msg-body td {{
    border: 1px solid {c['border']};
    padding: 5px 8px;
    text-align: left;
  }}

  .msg-body blockquote {{
    border-left: 3px solid {c['border']};
    margin: 6px 0;
    padding-left: 10px;
    color: {c['muted']};
  }}
</style>
</head>
<body>
  <div class="top-bar">
    <div class="top-title">&#9889; Llama trace</div>
    <div class="top-sub">{html.escape(session_name)}</div>
  </div>
  {"".join(blocks_html)}
</body>
</html>
"""

        # 5. Render to PDF
        status_log += "⏳ Rendering styled PDF with WeasyPrint...\n"
        HTML(string=html_doc).write_pdf(output_pdf)
        status_log += f"✅ Created styled PDF: {os.path.basename(output_pdf)} ({len(blocks_html)} messages)\n"
        return status_log, gr.update(value=output_pdf, visible=True)

    except Exception as exc:
        status_log += f"❌ PDF Generation Error: {exc}\n"
        return status_log, gr.update(visible=False)


# ==========================================
# GRADIO UI LAYOUT (TAB 1 & TAB 2)
# ==========================================
categories_list = ["Images", "Audio", "Documents"]

with gr.Blocks(css=css) as app:
    gr.HTML(
        """
        <div style="text-align: center; margin: 25px 0 15px 0;">
            <h1 style="color: white; font-weight: bold; font-size: 34px;">Universal Media Converter</h1>
            <p style="color: #adb5bd; font-size: 14px;">Fast, lightweight conversions for Images, Audio, Documents, and JSONL Chat Traces.</p>
        </div>
        """
    )

    with gr.Tabs():
        # ---------------- TAB 1 ----------------
        with gr.Tab("Universal Media Converter"):
            with gr.Column(elem_classes="main-box"):
                local_files = gr.File(label="Upload File(s) (Auto-detects format)", file_count="multiple")
                drive_id = gr.Textbox(
                    label="Or Google Drive File ID",
                    placeholder="Paste Drive ID here if not uploading locally...",
                )
                detect_banner = gr.Markdown("ℹ️ Upload a file to trigger auto-detection.")

                with gr.Row():
                    category_dropdown = gr.Dropdown(label="File Category", choices=categories_list, value="Images")
                    target_ext = gr.Dropdown(
                        label="Target Format",
                        choices=FORMAT_OPTIONS["Images"],
                        value="jpg",
                        allow_custom_value=True,
                    )

                convert_btn = gr.Button("Convert File", elem_classes="convert-btn")

                with gr.Row():
                    status_output = gr.Textbox(label="Process Log", interactive=False, lines=4)
                    download_btn = gr.DownloadButton(
                        "⬇️ Download Converted File",
                        elem_classes="download-btn",
                        visible=False,
                    )

            badges_markup = ""
            for category in categories_list:
                sub_badges = "".join(
                    f'<span class="badge">{ext.upper()}</span>' for ext in CATEGORY_MAP[category][:8]
                )
                badges_markup += (
                    f"<div style='margin-top:12px;'><b style='color:#dc3545;'>{category}:</b> "
                    f"<div class='badge-container'>{sub_badges}</div></div>"
                )

            gr.HTML(
                f"""
                <div style="max-width: 850px; margin: 30px auto; padding: 10px;">
                    <h4 style="color: white; margin-bottom: 5px;">Supported Formats Overview</h4>
                    {badges_markup}
                </div>
                """
            )

            local_files.change(
                fn=detect_file_info,
                inputs=[local_files],
                outputs=[category_dropdown, target_ext, detect_banner],
            )
            category_dropdown.change(
                fn=update_choices_for_category,
                inputs=[category_dropdown],
                outputs=[target_ext],
            )
            convert_btn.click(
                fn=process_file,
                inputs=[local_files, drive_id, category_dropdown, target_ext],
                outputs=[status_output, download_btn],
            )

        # ---------------- TAB 2 ----------------
        with gr.Tab("JSONL Trace to PDF"):
            with gr.Column(elem_classes="main-box"):
                # Control Settings at the top of Tab 2
                with gr.Column(elem_classes="controls-box"):
                    gr.Markdown("### ⚙️ Control Settings")
                    with gr.Row():
                        thinking_mode_input = gr.Radio(
                            label="THINKING_MODE",
                            choices=[
                                ("Preview (1-line collapsed)", "preview"),
                                ("Full (Complete reasoning)", "full"),
                                ("Hide (Remove thinking boxes)", "hide"),
                            ],
                            value="preview",
                        )
                        with gr.Column():
                            dark_mode_input = gr.Checkbox(
                                label="DARK_MODE (Dark theme; uncheck for white print background)",
                                value=True,
                            )
                            active_branch_input = gr.Checkbox(
                                label="ACTIVE_BRANCH_ONLY (Follow currNode active path only)",
                                value=True,
                            )

                jsonl_upload = gr.File(label="Upload Chat Trace (.jsonl)")
                jsonl_convert_btn = gr.Button("Generate Styled PDF", elem_classes="convert-btn")

                with gr.Row():
                    jsonl_status_output = gr.Textbox(label="Process Log", interactive=False, lines=4)
                    jsonl_download_btn = gr.DownloadButton(
                        "⬇️ Download Styled PDF",
                        elem_classes="download-btn",
                        visible=False,
                    )

            jsonl_convert_btn.click(
                fn=convert_jsonl_to_pdf,
                inputs=[jsonl_upload, thinking_mode_input, dark_mode_input, active_branch_input],
                outputs=[jsonl_status_output, jsonl_download_btn],
            )

if __name__ == "__main__":
    app.launch(server_name="0.0.0.0", server_port=10000)
