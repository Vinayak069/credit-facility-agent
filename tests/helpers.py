from cfa.terms import FacilityTerms

HEADER = ("loan_id,obligor_id,state,origination_date,original_principal,outstanding_principal,"
          "apr,original_term_months,fico,days_past_due,status")


def terms(**kw) -> FacilityTerms:
    base = dict(
        facility_limit=1_000_000, advance_rate=0.80, max_days_past_due=60, min_fico=600,
        max_term_months=60, max_apr=0.30, max_original_principal=50_000, excluded_states=["NY"],
        max_obligor_concentration=0.30, max_state_concentration=0.50, dq_dpd_threshold=30,
        max_delinquency_ratio=0.10, min_wa_fico=650,
    )
    base.update(kw)
    return FacilityTerms(**base)


def tape(rows: list[str]) -> str:
    return "\n".join([HEADER, *rows]) + "\n"


# Hand-checked example used in test_engine.py (see the arithmetic there).
SMALL_TAPE = tape([
    "A,ob1,CA,2025-01-01,20000,10000,0.15,36,700,0,current",
    "B,ob1,CA,2025-01-01,20000,10000,0.15,36,700,0,current",
    "C,ob2,TX,2025-01-01,20000,10000,0.15,36,640,45,delinquent",
    "D,ob3,NY,2025-01-01,20000,5000,0.15,36,700,0,current",
    "E,ob4,TX,2025-01-01,20000,8000,0.15,36,590,0,current",
    "F,ob5,CA,2025-01-01,20000,2000,0.15,36,700,150,charged_off",
    "G,ob6,FL,2025-01-01,20000,4000,0.35,36,700,0,current",
])
