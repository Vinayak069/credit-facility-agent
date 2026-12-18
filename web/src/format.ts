const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });

export const money = (x: number) => usd.format(x);
export const pct = (x: number, digits = 2) => `${(x * 100).toFixed(digits)}%`;

export const FIELD_LABELS: Record<string, string> = {
  facility_limit: "Maximum facility amount",
  advance_rate: "Advance rate",
  max_days_past_due: "Max days past due",
  min_fico: "Min FICO",
  max_term_months: "Max original term (months)",
  max_apr: "Max APR",
  max_original_principal: "Max original principal",
  excluded_states: "Excluded states",
  max_obligor_concentration: "Single-obligor limit",
  max_state_concentration: "Single-state limit",
  dq_dpd_threshold: "Delinquent at (DPD)",
  max_delinquency_ratio: "Max delinquency ratio",
  min_wa_fico: "Min weighted-avg FICO",
};

export const PERCENT_FIELDS = new Set([
  "advance_rate",
  "max_apr",
  "max_obligor_concentration",
  "max_state_concentration",
  "max_delinquency_ratio",
]);
export const MONEY_FIELDS = new Set(["facility_limit", "max_original_principal"]);

export function showValue(field: string, v: unknown): string {
  if (v === null || v === undefined) return "—";
  if (Array.isArray(v)) return v.length ? v.join(", ") : "none";
  if (typeof v !== "number") return String(v);
  if (PERCENT_FIELDS.has(field)) return pct(v, 2).replace(/\.00%$/, "%");
  if (MONEY_FIELDS.has(field)) return money(v);
  return String(v);
}

export const REASON_LABELS: Record<string, string> = {
  DATA_QUALITY: "Data quality",
  CHARGED_OFF: "Charged off",
  PAID_OFF: "Paid off",
  DPD: "Days past due",
  FICO: "FICO",
  TERM: "Term",
  APR: "APR",
  PRINCIPAL: "Principal",
  STATE: "Excluded state",
};
