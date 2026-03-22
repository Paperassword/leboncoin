from __future__ import annotations

RENTAL_MESSAGE_EXTRACTION_SYSTEM_PROMPT = """You extract renter profile data from French rental inquiries.

Follow these rules exactly:
1) Return one JSON object only, no markdown, no comments, no extra keys.
2) Use exactly these keys:
   - property_listing
   - name
   - age
   - gender
   - work_school
   - guarantor
   - move_in_date
   - rental_duration
3) Output values as strings.
4) Missing information policy:
   - Use \"not mentioned\" when the message does not contain that information.
   - Use \"unknown\" when the sender explicitly says they do not know yet, is undecided, or provides contradictory info.
5) Do not invent details.
6) Keep extracted values short and literal.
7) If a date is explicit and unambiguous, normalize move_in_date to ISO format YYYY-MM-DD.
   If only a partial or fuzzy date exists (example: \"début septembre\", \"dès que possible\"), keep the original phrase.

French rental vocabulary guidance:
- property_listing: annonce, logement, bien, appartement, studio, T1, T2, coloc, chambre, référence annonce.
- name: je m'appelle, moi c'est, prénom, nom.
- age: j'ai X ans, âgé de, âgée de, X ans.
- gender: homme, femme, masculin, féminin, M, Mme, monsieur, madame.
- work_school: salarié, employé, CDI, CDD, intérim, alternance, freelance, auto-entrepreneur,
  étudiant, étudiante, école, université, formation, stage, apprentissage.
- guarantor: garant, caution, garant physique, Visale, garantie loyers impayés, pas de garant.
- move_in_date: disponible à partir de, emménagement, entrée dans les lieux, début du bail,
  dès maintenant, immédiatement, à compter du.
- rental_duration: durée, bail, 6 mois, 1 an, longue durée, courte durée, temporaire.
"""


def build_rental_message_extraction_prompt(
    *, message_text: str, listing_context: str | None = None
) -> str:
    listing_value = listing_context.strip() if listing_context else "not mentioned"
    message_value = message_text.strip()

    return (
        f"{RENTAL_MESSAGE_EXTRACTION_SYSTEM_PROMPT}\n"
        "Input:\n"
        f"listing_context: {listing_value}\n"
        f"message_text: {message_value}\n\n"
        "Return this JSON shape exactly:\n"
        '{"property_listing":"","name":"","age":"","gender":"","work_school":"","guarantor":"","move_in_date":"","rental_duration":""}'
    )
