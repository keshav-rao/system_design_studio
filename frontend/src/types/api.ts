// ─── Planner / Validator / Project Types ─────────────────────────────────────

export interface DesignRequirements {
  expected_users?: number | null
  expected_qps?: number | null
  availability_target?: number | null
  data_durability_required: boolean
  regions: number
}

export interface FunctionalRequirement {
  id: string
  title: string
  description: string
  priority: 'must' | 'should' | 'could'
}

export interface DomainEntity {
  id: string
  name: string
  description: string
  attributes: string[]
  relationships: string[]
}

export interface DesignNode {
  id: string
  slug: string
  category: string
  layer: string
  replicas: number
  protocols: string[]
  limits: Record<string, any>
  config: Record<string, any>
  label?: string | null
  rationale?: string | null
  evidence_ids?: string[]
  assumptions?: string[]
  alternatives?: string[]
  position?: { x: number; y: number } | null
}

export interface DesignEdge {
  source_id: string
  target_id: string
  protocol?: string | null
  label?: string | null
}

export type Severity = 'error' | 'warning' | 'info'

export interface ValidationIssue {
  rule_id: string
  severity: Severity
  message: string
  node_ids: string[]
  edge_ids: string[]
  suggestion?: string | null
}

export interface ValidationResult {
  valid: boolean
  total_issues: number
  errors: number
  warnings: number
  infos: number
  issues: ValidationIssue[]
  rules_executed: string[]
  elapsed_ms: number
}

export interface EvidenceLink {
  id?: string | null
  chunk_id?: string | null
  source_id?: string | null
  source_title: string
  collection: string
  section_path?: string | null
  snippet: string
  relevance_score: number
}

export interface AlternativeConsidered {
  component_slug: string
  considered_against: string
  rationale: string
}

export interface InterviewQuestion {
  id: string
  question: string
  category: string
  options: string[]
  multiple?: boolean
  default_value?: any
  explanation?: string | null
}

export interface InterviewAnswer {
  question_id: string
  answer: any
}

export interface InterviewRequest {
  app_description: string
  answers: InterviewAnswer[]
}

export interface InterviewResponse {
  app_description: string
  completed: boolean
  questions: InterviewQuestion[]
  inferred_requirements: DesignRequirements
  analyzed_known_facts?: string[]
  analysis_mode?: string
}

export interface ProjectCreate {
  name: string
  app_name?: string | null
  description?: string | null
  is_public?: boolean
  discovery_questions?: InterviewQuestion[]
  discovery_answers?: InterviewAnswer[]
}

export interface ProjectUpdate {
  name?: string
  app_name?: string | null
  description?: string | null
  is_public?: boolean
  discovery_questions?: InterviewQuestion[]
  discovery_answers?: InterviewAnswer[]
}

export interface ProjectResponse {
  id: string
  name: string
  app_name?: string | null
  description?: string | null
  is_public?: boolean
  created_at: string
  updated_at: string
  status?: 'interviewing' | 'planning' | 'designed'
  versions_count: number
  has_canvas?: boolean
  canvas_saved_at?: string | null
  owner_username?: string | null
  access_role?: 'owner' | 'editor' | 'viewer'
  shared_with_count?: number
  discovery_questions?: InterviewQuestion[]
  discovery_answers?: InterviewAnswer[]
}

export interface AuthProvidersResponse {
  google: boolean
  github: boolean
  magic_link: boolean
  password?: boolean
  dev_bypass: boolean
  auth_required: boolean
}

export interface SignupRequest {
  email: string
  username: string
  password: string
  display_name?: string | null
}

export interface LoginRequest {
  identifier: string
  password: string
}

export interface UserResponse {
  id: string
  email: string
  username?: string | null
  display_name?: string | null
  avatar_url?: string | null
  is_verified: boolean
  needs_username: boolean
}

export interface AuthSessionResponse {
  user: UserResponse
  access_token: string
  token_type: string
}

export interface MagicLinkRequestResponse {
  sent: boolean
  message: string
  dev_magic_token?: string | null
}

export interface ProjectShareResponse {
  id: string
  project_id: string
  user_id: string
  username?: string | null
  email: string
  display_name?: string | null
  role: 'viewer' | 'editor'
  created_at: string
}

export interface CanvasSave {
  name: string
  document: { nodes: unknown[]; edges: unknown[] }
  base_revision?: number | null
  design_version?: number | null
}

export interface CanvasSaved { project_id: string; name: string; revision: number; updated_at: string }
export interface CanvasResponse extends CanvasSaved { design_version: number | null; document: unknown }

export interface PlanRequest {
  app_description: string
  requirements?: DesignRequirements | null
  functional_requirements?: FunctionalRequirement[]
  interview_answers: InterviewAnswer[]
  discovery_context?: string
}

export interface RedesignRequest {
  change_description: string
  requirements: DesignRequirements
  affected_node_ids: string[]
}

export interface DesignDiff {
  fromVersion: number
  toVersion: number
  addedNodes: string[]
  removedNodes: string[]
  updatedNodes: string[]
  changedRequirements: string[]
  addedEdges: string[]
  removedEdges: string[]
  affectedNodeIds: string[]
}

export interface DesignVersionResponse {
  id: string
  project_id: string
  version_number: number
  parent_version?: number | null
  creator?: 'planner' | 'user'
  validation_status?: 'valid' | 'warnings' | 'errors'
  title: string
  summary: string
  requirements: DesignRequirements
  nodes: DesignNode[]
  edges: DesignEdge[]
  assumptions: string[]
  evidence_links: EvidenceLink[]
  alternatives_considered: AlternativeConsidered[]
  unaddressed_requirements?: string[]
  open_questions?: string[]
  validation_issues: ValidationIssue[]
  architecture_ir?: ArchitectureIR | null
  adrs?: ArchitectureDecisionRecord[] | null
  is_valid: boolean
  created_at: string
  affected_node_ids?: string[]
  guardrail_report?: GuardrailReport | null
}

// ─── Canonical Architecture Intermediate Representation (Architecture IR v2.0) ─

export type ArchitectureLayer =
  | 'client'
  | 'edge'
  | 'gateway'
  | 'application'
  | 'compute'
  | 'data'
  | 'async'
  | 'storage'
  | 'infra'
  | 'security'
  | 'observability'

export type ProtocolType =
  | 'HTTP/REST'
  | 'gRPC'
  | 'GraphQL'
  | 'WebSocket'
  | 'SQL'
  | 'RESP'
  | 'Kafka'
  | 'AMQP'
  | 'S3 API'
  | 'DNS'
  | 'TCP'

export type CommunicationPattern =
  | 'sync_request_response'
  | 'async_event_publish'
  | 'streaming'
  | 'cache_aside'
  | 'write_through'
  | 'batch'

export type BoundaryType =
  | 'system_context'
  | 'cloud_region'
  | 'availability_zone'
  | 'vpc'
  | 'private_subnet'
  | 'public_subnet'
  | 'k8s_namespace'
  | 'security_enclave'

export interface ComponentScaling {
  min_replicas: number
  max_replicas: number
  current_replicas: number
  auto_scaling: boolean
  target_cpu_utilization?: number | null
}

export interface ComponentResourceSpec {
  vcpu: number
  ram_gb: number
  storage_gb: number
  iops?: number | null
  bandwidth_mbps?: number | null
}

export interface IRComponent {
  id: string
  catalog_slug: string
  category: string
  name: string
  layer: ArchitectureLayer
  purpose: string
  boundary_id?: string | null
  scaling: ComponentScaling
  resources: ComponentResourceSpec
  operational_limits: Record<string, unknown>
  configuration: Record<string, any>
  requirement_ids: string[]
  decision_id?: string | null
  evidence_ids: string[]
  assumptions: string[]
  alternatives_considered: string[]
}

export interface IRConnection {
  id: string
  source_id: string
  target_id: string
  protocol: ProtocolType
  pattern: CommunicationPattern
  data_classification: string
  payload_description: string
  synchronous: boolean
  timeout_ms?: number | null
  retry_count?: number | null
}

export interface IRBoundary {
  id: string
  name: string
  type: BoundaryType
  parent_boundary_id?: string | null
  metadata: Record<string, any>
}

export interface ArchitectureIR {
  schema_version: string
  project_id: string
  architecture_id: string
  version: number
  parent_version?: number | null
  created_at: string
  title: string
  summary: string
  boundaries: IRBoundary[]
  components: IRComponent[]
  connections: IRConnection[]
  requirements: DesignRequirements
  functional_requirements?: FunctionalRequirement[]
  domain_entities?: DomainEntity[]
  layout_metadata: Record<string, { x: number; y: number }>
}

// ─── Architecture Decision Records (ADRs) ────────────────────────────────────

export type DecisionStatus = 'proposed' | 'accepted' | 'superseded' | 'rejected'

export interface CriteriaScore {
  criterion: string
  raw_score: number
  weight: number
  weighted_score: number
  justification: string
}

export interface EvaluatedCandidate {
  slug: string
  name: string
  is_feasible: boolean
  elimination_reason?: string | null
  scores: CriteriaScore[]
  total_score: number
  pros: string[]
  cons: string[]
}

export interface DecisionContext {
  problem_statement: string
  requirement_ids: string[]
  target_qps: number
  max_latency_ms?: number | null
  durability_required: boolean
  strict_consistency_required: boolean
  budget_tier: string
}

export interface ArchitectureDecisionRecord {
  id: string
  title: string
  status: DecisionStatus
  category: string
  context: DecisionContext
  selected_candidate: string
  selected_candidate_name: string
  evaluated_candidates: EvaluatedCandidate[]
  rationale: string
  consequences: string[]
  evidence_links: EvidenceLink[]
}

// ─── Incremental Patch Engine Types ──────────────────────────────────────────

export type PatchOperation =
  | 'replace_component'
  | 'add_component'
  | 'remove_component'
  | 'update_scaling'
  | 'add_connection'
  | 'remove_connection'
  | 'update_layout'

export interface ArchitecturePatchRequest {
  operation: PatchOperation
  target_id: string
  parameters?: Record<string, any>
  rationale?: string | null
}

export interface PatchResultResponse {
  success: boolean
  message: string
  design: DesignVersionResponse
  architecture_ir: ArchitectureIR
  diff: DesignDiff
  validation: ValidationResult
}

// ─── Multi-Perspective View Types ───────────────────────────────────────────

export type ArchitecturePerspective =
  | 'container'   // C4 Level 2 Container Canvas (Default HLD, Image 1 style)
  | 'context'     // C4 Level 1 System Context (Actors, System Boundary, External Services)
  | 'deployment'  // Cloud Deployment Topology (Region, VPC, AZ-1, AZ-2, Subnets, Image 2 style)
  | 'sequence'    // Sequence & Event Flow (Step-by-step transaction walkthrough)

// ─── Capacity & Workload Simulation Types ────────────────────────────────────

export interface WorkloadInput {
  registered_users?: number
  active_user_ratio?: number
  concurrency_ratio?: number
  actions_per_minute?: number
  read_ratio?: number
  cache_hit_rate?: number
  avg_entity_size_kb?: number
  avg_payload_size_kb?: number
}

export interface WorkloadMetrics {
  dau: number
  peak_concurrent_users: number
  peak_rps: number
  read_rps: number
  write_rps: number
  db_read_rps: number
  db_write_rps: number
  working_set_memory_gb: number
  monthly_egress_gb: number
  monthly_requests: number
}

export interface ComponentCapacitySpec {
  component_id: string
  slug: string
  category: string
  recommended_replicas: number
  recommended_vcpu: number
  recommended_ram_gb: number
  max_supported_qps: number
  headroom_pct: number
}

export interface ArchitectureCapacityReport {
  workload: WorkloadInput
  metrics: WorkloadMetrics
  components: ComponentCapacitySpec[]
  total_recommended_vcpu: number
  total_recommended_ram_gb: number
  bottleneck_component_id?: string | null
  system_headroom_pct: number
}

// ─── Resource Pricing & FinOps Types ────────────────────────────────────────

export type CloudProvider = 'aws' | 'gcp' | 'azure' | 'self_hosted'

export interface ComponentCostItem {
  component_id: string
  slug: string
  category: string
  replicas: number
  vcpu_per_replica: number
  ram_gb_per_replica: number
  monthly_compute_usd: number
  monthly_storage_usd: number
  monthly_total_usd: number
}

export interface ProviderCostComparison {
  provider: string
  monthly_total_usd: number
  compute_usd: number
  database_usd: number
  cache_usd: number
  storage_usd: number
  egress_usd: number
  primary_cost_driver: string
}

export interface ArchitectureCostReport {
  currency: string
  selected_provider: string
  workload_metrics: WorkloadMetrics
  monthly_total_usd: number
  compute_total_usd: number
  database_total_usd: number
  cache_total_usd: number
  storage_total_usd: number
  egress_total_usd: number
  serverless_monthly_total_usd: number
  items: ComponentCostItem[]
  provider_comparison: Record<string, ProviderCostComparison>
  primary_cost_drivers: string[]
  finops_recommendations: string[]
}

export interface AdvisorRecommendation {
  topic: string
  method: string
  fit_reason: string
  tradeoffs: string[]
  implementation_notes: string[]
}

export interface AdvisorAskRequest {
  query: string
  design_version?: number | null
  limit?: number
  include_history?: boolean
}

export interface AdvisorMemoryEntryResponse {
  id: string
  project_id: string
  query: string
  intent: string
  answer: string
  recommendations: AdvisorRecommendation[]
  citations: EvidenceLink[]
  created_at: string
}

export interface GuardrailSafeFinding {
  category: string
  severity: 'blocker' | 'error' | 'warning' | 'info'
  action: 'allow' | 'warn' | 'block' | 'sanitize' | 'require_approval'
  reason_code: string
  message: string
  stage: string
  evidence_ids: string[]
  node_ids: string[]
}

export interface GuardrailReport {
  correlation_id: string
  status: 'allow' | 'warn' | 'block' | 'sanitize' | 'require_approval'
  warnings_count: number
  errors_count: number
  sanitized: boolean
  verified_facts_count: number
  assumptions_count: number
  recommendations_count: number
  findings: GuardrailSafeFinding[]
  stages_evaluated: string[]
  retry_count: number
}

export interface AdvisorAskResponse {
  project_id: string
  query: string
  detected_intents: string[]
  project_context_summary: string
  memory_turns_used: number
  answer: string
  recommendations: AdvisorRecommendation[]
  citations: EvidenceLink[]
  retrieval_mode: string
  entry_id?: string | null
  guardrail_report?: GuardrailReport | null
}

export interface AdvisorMemoryResponse {
  project_id: string
  project_context_summary: string
  entries: AdvisorMemoryEntryResponse[]
}





