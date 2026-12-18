export type Citation = { section_id: string; quote: string };

export type Term = {
  field: string;
  value: number | string[] | null;
  citation: Citation | null;
  grounded: boolean;
  needs_review?: boolean;
  issues: string[];
  source: "rules" | "agent" | "human" | null;
};

export type LoanResult = {
  loan_id: string;
  obligor_id: string;
  state: string;
  outstanding_principal: number;
  eligible: boolean;
  reasons: string[];
  detail: string[];
};

export type Excess = { kind: "obligor" | "state"; key: string; balance: number; limit: number; excess: number };
export type Covenant = { name: string; value: number; threshold: number; direction: "max" | "min"; passed: boolean };

export type Report = {
  pool_balance: number;
  dq_flagged_balance: number;
  eligible_balance: number;
  ineligible_balance: number;
  ineligible_by_reason: Record<string, number>;
  excess_concentrations: Excess[];
  total_excess: number;
  adjusted_eligible_balance: number;
  advance_rate: number;
  borrowing_base: number;
  facility_limit: number;
  outstanding_advances: number;
  availability: number;
  borrowing_base_deficiency: number;
  covenants: Covenant[];
  loans: LoanResult[];
  counts: Record<string, number>;
};

export type TraceStep =
  | { turn: number; kind: "text"; text: string }
  | { turn: number; kind: "tool"; tool: string; input: Record<string, unknown>; output: string; is_error: boolean };

export type Run = {
  id: string;
  created_at?: string;
  agreement_name?: string;
  tape_name?: string;
  extractor: "rules" | "agent";
  terms: Term[];
  missing: string[];
  report: Report | null;
  trace: TraceStep[];
  agent_notes: string;
  agent_error: string | null;
  usage: { input_tokens: number; output_tokens: number } | null;
  extract_seconds: number;
  sections: { section_id: string; title: string; chars: number }[];
  outstanding_advances: number;
};

export type RunSummary = {
  id: string;
  created_at: string;
  agreement_name: string;
  tape_name: string;
  extractor: string;
  borrowing_base: number | null;
  missing: string[];
};
