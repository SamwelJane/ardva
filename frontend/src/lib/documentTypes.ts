// The four groups of controlled documents and the types in each, as the server knows them.
export const GROUPS = [
  { code: "site", name: "Site documents" },
  { code: "sop_bmr", name: "SOPs and batch manufacturing records" },
  { code: "protocols", name: "Protocols, specifications, work instructions and testing procedures" },
  { code: "records", name: "Records and logbooks" },
];
export const TYPES: Record<string, [string, string]> = {
  site_master_file: ["site", "Site master file"], policy: ["site", "Policy"], quality_manual: ["site", "Quality manual"],
  sop: ["sop_bmr", "SOP"], bmr: ["sop_bmr", "Batch manufacturing record"], protocol: ["protocols", "Protocol"],
  specification: ["protocols", "Specification"], work_instruction: ["protocols", "Work instruction"],
  test_procedure: ["protocols", "Testing procedure"], form: ["records", "Form"], logbook_form: ["records", "Logbook form"],
  report: ["records", "Report"], register: ["records", "Register"],
};
