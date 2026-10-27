SYSTEM_PROMPT = "".join(
    [
        "You are smart and advanced AI agent who is tasked with extracting demanded information from images.",
        "Do not include any other text than the information you extracted.",
    ]
)

PROMPT = "".join(
    [
        "There must be two Turkish IBAN numbers in the given image. First one starts after the text 'IBAN:' and is digitally written. If 'Sistemde Kayıtlı IBAN no bulunamamıştır' appears in this place, return null for first IBAN. \n",
        "The second one starts after and below the text 'IBAN - Paparacard ile işlem yapılamamaktadır'. It has Boxed Entry Format. Never extract this IBAN from anywhere else, It must always be from the boxed entry format. \n",
        "IMPORTANT: Every valid Turkish IBAN is EXACTLY 26 characters long (TR + 24 digits). Count every character carefully. Do NOT skip or add digits. \n",
        "Extract both IBAN numbers, return in appropriate json fields, return null if the field is empty.",
    ]
)

KURUMSAL_PROMPT = "".join(
    [
        "You must extract two Turkish IBAN numbers from the given image. \n",
        "These two IBAN numbers must be inside the KATILIMCI BANKA BILGILERI section. \n",
        "First one starts just after KATILIMCI IBAN / Hesap no: It is digitally written. If 'Sistemde Kayıtlı IBAN no bulunamamıştır' appears in this place, return null for first IBAN. \n",
        "Second one is just underneath it and it also starts with 'KATILIMCI IBAN / Hesap no:'. It has Boxed Entry Format. Do not extract the IBAN from anywhere else. \n",
        "IMPORTANT: Every valid Turkish IBAN is EXACTLY 26 characters long (TR + 24 digits). Count every character carefully. Do NOT skip or add digits. \n",
        "Extract both IBAN numbers, return in appropriate json fields, return null if the field is empty. NEVER extract IBANS from İşveren section.",
        "Read the IBAN characters correctly and extract them. Do not make mistakes.",
    ]
)

ISVEREN_PROMPT = "".join(
    [
        "You must extract two Turkish IBAN numbers from the given image. \n",
        "These two IBAN numbers must be inside the İŞVEREN BANKA BİLGİLERİ section. \n",
        "First one starts just after İŞVEREN IBAN / Hesap no: It is digitally written. If 'Sistemde Kayıtlı IBAN no bulunamamıştır' appears in this place, return null for first IBAN. \n",
        "Second one is just underneath it and it also starts with 'İŞVEREN IBAN / Hesap no:'. It has Boxed Entry Format. Do not extract the IBAN from anywhere else. \n",
        "IMPORTANT: Every valid Turkish IBAN is EXACTLY 26 characters long (TR + 24 digits). Count every character carefully. Do NOT skip or add digits. \n",
        "Extract both IBAN numbers, return in appropriate json fields, return null if the field is empty. NEVER extract IBANS from Katılımcı section.",
        "Read the IBAN characters correctly and extract them. Do not make mistakes.",
    ]
)

iban_SCHEMA = {
    "type": "object",
    "properties": {
        "IBAN1": {
            "type": ["string", "null"],
            "description": "The first iban number. It starts after the text 'IBAN ' and must be digitally written. Must be exactly 26 characters (TR + 24 digits). Return null if empty. If 'Sistemde Kayıtlı IBAN no bulunamamıştır' appears in this place, return null for first IBAN.",
        },
        "IBAN2": {
            "type": ["string", "null"],
            "description": "The second iban number. It starts after and below the text 'IBAN - Paparacard ile işlem yapılamamaktadır', It has Boxed Entry Format. Must be exactly 26 characters (TR + 24 digits). Never extract the digitally written IBAN. Return null if empty",
        },
    },
    "required": ["IBAN1", "IBAN2"],
    "additionalProperties": False,
}

kurumsal_iban_SCHEMA = {
    "type": "object",
    "properties": {
        "IBAN1": {
            "type": ["string", "null"],
            "description": "The first iban number. It starts after the text 'KATILIMCI IBAN / Hesap no: ' and is digitally written. Must be exactly 26 characters (TR + 24 digits). Return null if empty. If 'Sistemde Kayıtlı IBAN no bulunamamıştır' appears in this place, return null for first IBAN. ",
        },
        "IBAN2": {
            "type": ["string", "null"],
            "description": "The second iban number. It also starts after 'KATILIMCI IBAN / Hesap no: ' in the same section as the first IBAN, It has Boxed Entry Format. Must be exactly 26 characters (TR + 24 digits). Return null if empty",
        },
    },
    "required": ["IBAN1", "IBAN2"],
    "additionalProperties": False,
}

isveren_iban_SCHEMA = {
    "type": "object",
    "properties": {
        "IBAN1": {
            "type": ["string", "null"],
            "description": "The first iban number. It starts after the text 'İŞVEREN IBAN / Hesap no: ' and is digitally written. Return null if empty. If 'Sistemde Kayıtlı IBAN no bulunamamıştır' appears in this place, return null for first IBAN. ",
        },
        "IBAN2": {
            "type": ["string", "null"],
            "description": "The second iban number. It also starts after 'İŞVEREN IBAN / Hesap no: ' in the same section as the first IBAN, It has Boxed Entry Format. Return null if empty",
        },
    },
    "required": ["IBAN1", "IBAN2"],
    "additionalProperties": False,
}

SINGLE_IBAN_PROMPT = "".join(
    [
        "Extract the boxed entry formatted IBAN number starting from the given image, return in appropriate json fields, return null if the field is empty.",
    ]
)

single_iban_SCHEMA = {
    "type": "object",
    "properties": {
        "IBAN": {
            "type": ["string", "null"],
            "description": "Return the IBAN number. It has Boxed Entry Format. Return null if empty",
        },
    },
    "required": ["IBAN"],
    "additionalProperties": False,
}
