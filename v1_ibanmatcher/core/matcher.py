from __future__ import annotations

import base64
import os
import re
import time

from core.config import DEBUG_IMAGE_SAVE_DIR, SERVICE_DEBUG
from core.errors import ServiceError
from core.files import decode_file_data
from core.iban import (
    check_iban_legitimacy,
    clean_iban_candidate,
    compare_ibans,
    find_pages_with_text,
    iban_paste_output,
)
from core.logging import log
from core.ocr import extract_markdown_and_page_images
from core.prompts import KURUMSAL_PROMPT, PROMPT, SYSTEM_PROMPT, iban_SCHEMA, kurumsal_iban_SCHEMA
from core.vlm import send_ai_req_async


def save_data_url_image(data_url: str, page_index: int) -> str:
    os.makedirs(DEBUG_IMAGE_SAVE_DIR, exist_ok=True)
    image_b64 = data_url.split(",", 1)[1] if data_url.startswith("data:") and "," in data_url else data_url
    output_path = os.path.join(DEBUG_IMAGE_SAVE_DIR, f"vlm_page_{page_index}.png")
    with open(output_path, "wb") as handle:
        handle.write(base64.b64decode(image_b64))
    return output_path


async def process_base64_file(
    file_data: str,
    distance_threshold: int,
    debug: bool,
    reference_key: str,
) -> dict:
    ts = time.time()
    decoded = decode_file_data(file_data)
    if decoded.file_kind not in {"pdf", "image"}:
        raise ServiceError(400, f"Unsupported file type: {decoded.mime_type}")

    log("info", reference_key, "reading file with OCR service")
    md_total_content, vlm_page_images = await extract_markdown_and_page_images(
        file_data=decoded.data_url,
        file_bytes=decoded.file_bytes,
        mime_type=decoded.mime_type,
        payload=decoded.payload,
        reference_key=reference_key,
    )
    if not md_total_content:
        raise ServiceError(500, "OCR parsing failed: markdown content not found")

    log("info", reference_key, "read file succeeded, took %.2f seconds", time.time() - ts)
    log("info", reference_key, "extracting relevant pages")
    t_er = time.time()
    iban_pages = find_pages_with_text(md_total_content, keywords=["IBAN", "1BAN", "18AN", "paparacard", "Paparacard", "Banka Bilgileriniz", "BANKA", "HESAP"])
    if not iban_pages:
        log("warning", reference_key, "no IBAN pages found")
        return {"output": iban_paste_output(None, None, None)}

    iban_texts = [(iban_page, md_total_content[iban_page]) for iban_page in sorted(iban_pages)]
    katilimci_section = [
        (i, re.search(r"(KAT.L.MC..*?)(?=..VEREN\sBANKA\sB.LG.LER.)", iban_text, flags=re.DOTALL | re.IGNORECASE))
        for (i, iban_text) in iban_texts
    ]
    katilimci_section = [x for x in katilimci_section if x[1] is not None]
    log(
        "info",
        reference_key,
        "relevant pages found=%s katilimci_sections=%s (%.2fs)",
        len(iban_pages),
        len(katilimci_section),
        time.time() - t_er,
    )

    digital_ibans = []
    boxed_ibans = []
    iban_page_index = iban_pages[0]
    is_kurumsal = False

    if katilimci_section:
        is_kurumsal = True
        t_ir = time.time()
        iban_page_index = katilimci_section[0][0]
        katilimci_section_text = katilimci_section[0][1].group(1).strip()
        iban_candidates = re.findall(r"([A-Z]{2}\d{2}(?:[ \t\r\n]*[\d\w])+)", katilimci_section_text)
        for cand in iban_candidates:
            cleaned = clean_iban_candidate(cand)
            if check_iban_legitimacy(cleaned):
                digital_ibans.append(cleaned)
        log(
            "info",
            reference_key,
            "katilimci regex extracted digital_ibans=%s page_index=%s (%.2fs)",
            len(digital_ibans),
            iban_page_index,
            time.time() - t_ir,
        )

    if not is_kurumsal:
        t_ei = time.time()
        first_iban_section = [
            (i, re.search(r"^.*?papar[ao]?", iban_text, flags=re.DOTALL | re.IGNORECASE)) for i, iban_text in iban_texts
        ]
        first_iban_section = [x for x in first_iban_section if x[1] is not None]
        if first_iban_section:
            iban_page_index = first_iban_section[0][0]
            first_iban_text = first_iban_section[0][1].group(0).strip()
            first_iban_candidates = re.findall(r"([A-Z]{2}\d{2}(?:[ \t\r\n]*[\d\w])+)", first_iban_text)
            for cand in first_iban_candidates:
                cleaned = clean_iban_candidate(cand)
                if check_iban_legitimacy(cleaned):
                    digital_ibans.append(cleaned)
                    break
        second_iban_section = [
            (i, re.search(r"papar[ao]\w*(.*?)nakit\s+i?htiyaci", iban_text, flags=re.DOTALL | re.IGNORECASE))
            for i, iban_text in iban_texts
        ]
        second_iban_section = [x for x in second_iban_section if x[1] is not None]
        if second_iban_section:
            if not first_iban_section:
                iban_page_index = second_iban_section[0][0]
            second_iban_text = second_iban_section[0][1].group(1).strip()
            second_iban_candidates = re.findall(r"([A-Z]{2}\d{2}(?:[ \t\r\n]*[\d\w])+)", second_iban_text)
            for cand in second_iban_candidates:
                cleaned = clean_iban_candidate(cand)
                if check_iban_legitimacy(cleaned):
                    boxed_ibans.append(cleaned)
                    break
        log(
            "info",
            reference_key,
            "bireysel regex extracted digital_ibans=%s boxed_ibans=%s page_index=%s (%.2fs)",
            len(digital_ibans),
            len(boxed_ibans),
            iban_page_index,
            time.time() - t_ei,
        )

    if not digital_ibans or not boxed_ibans:
        log("warning", reference_key, "missing IBANs after regex, falling back to VLM")
        t_wd = time.time()
        prompt = KURUMSAL_PROMPT if katilimci_section else PROMPT
        schema = kurumsal_iban_SCHEMA if katilimci_section else iban_SCHEMA
        vlm_markdown = md_total_content[iban_page_index]
        vlm_content = [{"type": "text", "text": vlm_markdown}]
        if iban_page_index < len(vlm_page_images):
            vlm_content = [{"type": "image_url", "image_url": {"url": vlm_page_images[iban_page_index]}}]
            if SERVICE_DEBUG:
                saved_path = save_data_url_image(vlm_page_images[iban_page_index], iban_page_index)
                log("debug", reference_key, "saved VLM page image to disk: %s", saved_path)

        iban_qa_results = await send_ai_req_async(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=prompt,
            content=vlm_content,
            schema=schema,
        )
        log("info", reference_key, "VLM results: %s", iban_qa_results)

        # --- Retry: if IBAN length is wrong (25/27), ask VLM again ---
        retry_needed = False
        for field in ("IBAN1", "IBAN2"):
            raw = iban_qa_results.get(field)
            if raw and isinstance(raw, str):
                stripped = re.sub(r"\s", "", raw)
                if stripped.startswith("TR") and len(stripped) in (25, 27):
                    retry_needed = True
                    log("warning", reference_key, "VLM %s has %d chars (expected 26), retrying", field, len(stripped))

        if retry_needed:
            # Build a targeted retry prompt: only re-read the field(s) with wrong length,
            # and explicitly instruct the model to keep other fields as they were (null stays null).
            bad_fields = []
            good_fields = []
            for field in ("IBAN1", "IBAN2"):
                raw = iban_qa_results.get(field)
                if raw and isinstance(raw, str):
                    stripped = re.sub(r"\s", "", raw)
                    if stripped.startswith("TR") and len(stripped) in (25, 27):
                        bad_fields.append(field)
                    else:
                        good_fields.append(field)
                else:
                    good_fields.append(field)

            field_instructions = []
            for field in bad_fields:
                field_instructions.append(
                    f"- {field}: You returned a value with the wrong length. Re-read ONLY this IBAN from the image "
                    f"very carefully, counting each digit one by one. It must be EXACTLY 26 characters: 'TR' + 24 digits."
                )
            for field in good_fields:
                prev_val = iban_qa_results.get(field)
                if prev_val is None:
                    field_instructions.append(f"- {field}: Keep this as null. Do NOT fill it in.")
                else:
                    field_instructions.append(f"- {field}: Keep the value you already returned: {prev_val}")

            retry_prompt = (
                "You previously returned an IBAN with the wrong number of characters. "
                "A valid Turkish IBAN is EXACTLY 26 characters: 'TR' followed by exactly 24 digits. "
                "Please correct your answer following these instructions for each field:\n"
                + "\n".join(field_instructions)
                + "\nReturn the corrected result in the same JSON format."
            )
            log("info", reference_key, "VLM retry: sending corrective prompt (bad=%s, good=%s)", bad_fields, good_fields)
            retry_results = await send_ai_req_async(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=retry_prompt,
                content=vlm_content,
                schema=schema,
            )
            log("info", reference_key, "VLM retry results: %s", retry_results)
            # Merge: only overwrite the bad fields from retry, keep good fields from original
            for field in bad_fields:
                iban_qa_results[field] = retry_results.get(field)

        if iban_qa_results.get("IBAN1"):
            cleaned = clean_iban_candidate(iban_qa_results["IBAN1"])
            if cleaned and not digital_ibans:
                digital_ibans.append(cleaned)
        if iban_qa_results.get("IBAN2"):
            cleaned = clean_iban_candidate(iban_qa_results["IBAN2"])
            if cleaned and not boxed_ibans:
                boxed_ibans.append(cleaned)

        # Best-effort: if still wrong length after retry, accept raw TR-prefixed string
        # Accept 23-29 chars to cover cases where VLM drops or adds 1-3 digits
        if not digital_ibans and iban_qa_results.get("IBAN1"):
            raw1 = re.sub(r"\s", "", iban_qa_results["IBAN1"]).upper()
            if raw1.startswith("TR") and 23 <= len(raw1) <= 29:
                log("warning", reference_key, "best-effort IBAN1 (len=%d): %s", len(raw1), raw1)
                digital_ibans.append(raw1)
        if not boxed_ibans and iban_qa_results.get("IBAN2"):
            raw2 = re.sub(r"\s", "", iban_qa_results["IBAN2"]).upper()
            if raw2.startswith("TR") and 23 <= len(raw2) <= 29:
                log("warning", reference_key, "best-effort IBAN2 (len=%d): %s", len(raw2), raw2)
                boxed_ibans.append(raw2)

        log(
            "info",
            reference_key,
            "VLM fallback completed digital_ibans=%s boxed_ibans=%s (%.2fs)",
            len(digital_ibans),
            len(boxed_ibans),
            time.time() - t_wd,
        )

    log("info", reference_key, "Digital candidates=%s Boxed candidates=%s", digital_ibans, boxed_ibans)
    final_iban2 = boxed_ibans[0] if boxed_ibans else None
    digital_iban = digital_ibans[0] if digital_ibans else None
    is_match = compare_ibans(digital_iban, final_iban2, distance_threshold)

    res = {"output": iban_paste_output(is_match, digital_iban, final_iban2)}
    if debug:
        log("debug", reference_key, "debug response fields enabled")
        res["output"]["iban1"] = digital_iban or ""
    return res
