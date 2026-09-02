import re
import json
import os

# Helper functions (same)
def save_snippet(save_dir, text, filename):
    path = os.path.join(save_dir, filename)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text.strip())

def extract_json_from_text(text: str) -> dict:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    try:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            return json.loads(match.group(0))
    except:
        pass
    return {"error": "json_parsing_failed", "raw": text[:500]}

def levenshtein_distance(s1: str, s2: str) -> int:
    """
    Compute edit distance between two strings.
    """
    if len(s1) < len(s2):
        return levenshtein_distance(s2, s1)

    if len(s2) == 0:
        return len(s1)

    previous_row = list(range(len(s2) + 1))
    for i, c1 in enumerate(s1):
        current_row = [i + 1]
        for j, c2 in enumerate(s2):
            insertions = previous_row[j + 1] + 1
            deletions = current_row[j] + 1
            substitutions = previous_row[j] + (c1 != c2)
            current_row.append(min(insertions, deletions, substitutions))
        previous_row = current_row

    return previous_row[-1]

async def send_ai_req_async(client, MODEL_NAME, system_prompt, user_prompt, content, schema):
    try:
        response = await client.chat.completions.create(
            model=MODEL_NAME,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": content},
                {"role": "user", "content": user_prompt}
            ],
            max_tokens=2048,
            temperature=0,
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "schema1",
                    "schema": schema,
                    "strict": True
                }
            }
        )
        raw_content = response.choices[0].message.content
        return extract_json_from_text(raw_content)
    except Exception as e:
        return {"error": "api_call_failed", "reason": str(e)}

def remove_base64_images(content):
    content = re.sub(r'!\[.*?\]\(data:image/[^)]+\)', '', content)
    content = re.sub(r'<img[^>]+src="data:image/[^">]+"[^>]*>', '', content)
    content = re.sub(r'\n\s*\n', '\n', content).strip()
    return content

def find_pages_with_headers(pages, keywords=None):
    if not keywords:
        return []
    pattern = re.compile(r'^#{1,2}\s.*(?:' + '|'.join(keywords) + r').*$', re.IGNORECASE | re.MULTILINE)
    return [page_num for page_num, text in enumerate(pages) if pattern.search(text)]

def find_content_pages_with_headers(pages, keywords):
    """
    Finds pages with headers containing keywords.
    If the matching header is the LAST header on its page, includes the next page too
    (assuming content flows over).
    """
    if not keywords or not pages:
        return []

    # Pattern to match possible headers: #, ##, **bold**, *bullet*, __underline__
    header_pattern = re.compile(
        r'^(\s*#{1,2}\s+.*s*)$',
        re.MULTILINE | re.IGNORECASE
    )

    # Pattern to match headers that contain any of the keywords
    keyword_pattern = re.compile(
        '(' + '|'.join(re.escape(kw) for kw in keywords) + ')',
        re.IGNORECASE
    )

    relevant_page_indices = set()

    for page_idx, text in enumerate(pages):
        # Find all lines that look like headers
        header_lines = []
        for line in text.strip().split('\n'):
            if header_pattern.match(line):
                header_lines.append(line)

        # If no headers, skip
        if not header_lines:
            continue

        # Check if any header contains keyword
        matching_headers = [
            h for h in header_lines
            if keyword_pattern.search(h)
        ]

        if not matching_headers:
            continue

        # For each matching header, check if it's the LAST header on the page
        last_header = header_lines[-1].strip()

        for header in matching_headers:
            header = header.strip()
            # If this matching header is the last one on the page
            if header == last_header:
                # Likely content continues → add current and next page
                relevant_page_indices.add(page_idx)
                if page_idx + 1 < len(pages):
                    relevant_page_indices.add(page_idx + 1)
            else:
                # Not the last header → content probably ends before next section
                relevant_page_indices.add(page_idx)

    return sorted(relevant_page_indices)

def find_pages_with_text(pages, keywords=None):
    if not keywords:
        return []
    # Add word boundaries \b to match whole words only
    pattern = re.compile(r'\b(?:' + '|'.join(re.escape(k) for k in keywords) + r')\b', re.IGNORECASE | re.MULTILINE)
    return [page_num for page_num, text in enumerate(pages) if pattern.search(text)]

def find_pages_with_appendix_keywords(pages, keywords):
    """
    Finds pages containing keywords in main text OR in an appendix (Ek) whose title contains the keyword.
    If a keyword is found in an appendix title (e.g. 'Ek-1: SLA'), includes that appendix's full content.
    """
    if not keywords:
        return []

    # Compile keyword pattern
    keyword_pattern = re.compile(
        r'\b(?:' + '|'.join(re.escape(kw) for kw in keywords) + r')\b',
        re.IGNORECASE
    )

    # Pattern to detect appendix headers: Ek-1, Ek 2, Appendix A, etc.
    appendix_pattern = re.compile(
        r'^\s*(?:Ek[-\s]*[0-9IVX]+|Ek[-\s]*[A-Za-z]|Appendix\s+[A-Za-z0-9]|Ek\s*:\s*\d+)'
        r'[-:\s]+(.+?)(?:$|\n|\r)',
        re.IGNORECASE | re.MULTILINE
    )

    relevant_page_indices = set()

    # Step 1: Add pages where keyword appears in regular text
    for page_idx, text in enumerate(pages):
        if keyword_pattern.search(text):
            relevant_page_indices.add(page_idx)

    # Step 2: Look for appendices with keyword in their title
    for page_idx, text in enumerate(pages):
        matches = appendix_pattern.findall(text)
        for title in matches:
            if keyword_pattern.search(title):
                # Found keyword in appendix title → likely important
                # Assume appendix starts here and continues until next Ek/Appendix or end
                relevant_page_indices.add(page_idx)  # include current

                # Look forward: add next pages until new appendix or header
                j = page_idx + 1
                while j < len(pages):
                    # Check if new appendix or major header starts
                    if appendix_pattern.search(pages[j]) or re.search(r'^#{1,2}\s+', pages[j], re.MULTILINE):
                        break
                    relevant_page_indices.add(j)
                    j += 1

    return sorted(relevant_page_indices)


def fix_ocr_errors(text):
    """Fix common OCR misread characters."""
    corrections = {
        'S': '5',
        's': '5',
        'O': '0',
        'o': '0',
        'I': '1',
        'i': '1',
        'l': '1',
        'B': '8',  # Optional: sometimes confused
        # Add more if needed
    }
    for wrong, right in corrections.items():
        text = text.replace(wrong, right)
    return text

def check_iban_legitimacy(iban):
    if not iban:
        return False
    if 16 <= len(iban) <= 31:
        if sum(1 for char in iban if char.isalpha()) > 4:
            return False
        return True
    return False

def clean_iban_candidate(candidate):
    # Step 1: Fix OCR errors
    corrected = fix_ocr_errors(candidate)
    
    # Step 2: Remove all whitespace
    cleaned = re.sub(r'\s', '', corrected)
    # print(cleaned)
    # Step 3: Extract TR followed by 25 more alphanumeric chars (total 26)
    match = re.match(r'(TR\d{2}[A-Z0-9]{22})', cleaned, re.IGNORECASE)
    
    if match:
        iban = match.group(1).upper()[:26]
        
        # Final validation: must be 26 chars, starts with TR, rest alphanumeric
        if len(iban) == 26 and iban.startswith("TR") and iban[2:].isdigit():
            return iban
        else:
            # print(f"⚠️  IBAN structure invalid (non-digit after TR?): {iban}")
            # return None
            pass
    else:
        # print(f"❌ Could not extract valid IBAN from: {candidate}")
        # return None
        pass