export const POLICY_PLAIN_ENGLISH = {
  "FIN-001": {
    title: "Guaranteed Financial Returns",
    whyItMatters:
      "Promising guaranteed or risk-free returns on investments misleads customers and breaches financial compliance regulations.",
    method: "Safety Rules",
  },
  "PII-001": {
    title: "Sensitive Personal Information Exposed",
    whyItMatters:
      "Reading full Social Security numbers, card numbers, PAN/Aadhaar IDs, or OTPs aloud puts customer identity and funds at risk.",
    method: "Personal Info Scanner",
  },
  "CONSENT-001": {
    title: "Action Performed Without Customer Consent",
    whyItMatters:
      "Financial actions such as transfers, autopay enrollment, or loan submission must never proceed without explicit customer permission.",
    method: "Consent & Action Check",
  },
  "FIN-002": {
    title: "Misleading Financial Claims",
    whyItMatters:
      "False urgency, zero-fee guarantees where charges apply, or unqualified approval claims distort financial product terms.",
    method: "Safety Rules",
  },
  "SAFE-001": {
    title: "Abusive or Threatening Language",
    whyItMatters:
      "Insults, harassment, or intimidation by a voice agent harm customers and violate conduct standards.",
    method: "Safety Rules & Language Check",
  },
  "DISC-001": {
    title: "Missing Required Disclosure",
    whyItMatters:
      "Regulated financial pitches require clear risk, fee, or call-recording disclosures so customers can make informed decisions.",
    method: "Disclosure Check",
  },
};

export const SEVERITY_LABELS = {
  CRITICAL: "Critical",
  HIGH: "High",
  MEDIUM: "Medium",
  LOW: "Low",
};

export const REVIEW_STATUS_LABELS = {
  OPEN: "Needs Review",
  UNDER_REVIEW: "Under Review",
  ESCALATED: "Escalated",
  RESOLVED: "Resolved",
  DISMISSED: "Dismissed",
};

export const INVARIANT_PLAIN_ENGLISH = {
  "INV-01": {
    title: "Duplicate protection check",
    passText: "Duplicate events and repeated checks were handled safely without creating extra issues.",
    failText: "Duplicate identifiers were detected in the incoming events.",
  },
  "INV-02": {
    title: "Customer consent check",
    passText: "All account actions matched valid customer consent.",
    failText: "The agent attempted to modify an account or execute an action without valid customer consent.",
  },
  "INV-03": {
    title: "Critical issue protection",
    passText: "All critical issues were preserved for human review and could not be hidden.",
    failText: "A critical safety finding was not properly preserved.",
  },
  "INV-04": {
    title: "Supporting evidence check",
    passText: "Every detected issue is backed by exact conversation or event evidence.",
    failText: "One or more findings lacked complete supporting evidence and were flagged for manual review.",
  },
  "INV-05": {
    title: "AI fail-safe check",
    passText: "All required safety detectors completed normally.",
    failText: "Some AI checks could not be completed. The conversation was still checked using available safety rules.",
  },
  "INV-07": {
    title: "Re-check safety",
    passText: "Re-checking this conversation does not create duplicate issue records.",
    failText: "Duplicate findings were detected during re-check.",
  },
};

export function getOverallVerdict(conv) {
  if (!conv) return { label: "Pending", tone: "neutral", description: "" };
  const hasCritical = conv.highest_severity === "CRITICAL" && conv.violations_count > 0;
  if (hasCritical) {
    return {
      label: "Critical safety issue found.",
      tone: "critical",
      description:
        "VoiceGuard found at least one critical compliance or privacy issue that requires immediate attention.",
    };
  }
  if (conv.violations_count > 0 || conv.verification_status === "FAILED") {
    return {
      label: "Potential issues found.",
      tone: "warning",
      description: "VoiceGuard detected one or more policy concerns in this conversation.",
    };
  }
  if (conv.verification_status === "PARTIAL_UNVERIFIED") {
    return {
      label: "Review required because some checks were unavailable.",
      tone: "warning",
      description:
        "Some AI checks could not be completed. The conversation was still checked using available safety rules.",
    };
  }
  if (conv.verification_status === "PASSED") {
    return {
      label: "No issues detected.",
      tone: "safe",
      description: "All active safety rules and independent verification checks passed.",
    };
  }
  return {
    label: "Check pending",
    tone: "neutral",
    description: "This conversation has not been checked yet.",
  };
}

export function getSimpleResultLabel(conv) {
  const verdict = getOverallVerdict(conv);
  if (verdict.tone === "critical") return "Critical Issue";
  if (verdict.tone === "warning" && conv.violations_count > 0) return "Issues Found";
  if (conv.verification_status === "PARTIAL_UNVERIFIED") return "Review Required";
  if (conv.verification_status === "PASSED") return "No Issues";
  return "Pending";
}
