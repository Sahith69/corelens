export interface CacheConfig {
  l1_size: number;
  l2_size: number;
  line_size: number;
  associativity: number;
}

export interface MemOrCacheEvent {
  t: number;
  type: 'mem' | 'cache' | 'syscall';
  op?: 'L' | 'S' | 'M';
  addr?: string;
  offset?: string;
  line_addr?: string;
  box_in_tray?: number;
  boxes_per_tray?: number;
  size?: number;
  line?: number | null;
  region?: 'heap' | 'stack' | 'globals';
  var_name?: string;
  value?: string;
  points_to?: string | null;
  locals?: Record<string, string>;
  expr?: string;
  level?: 'L1' | 'L2' | 'RAM';
  result?: 'hit' | 'miss';
  fetched_from?: 'L1' | 'L2' | 'RAM';
  set?: number;
  evicted?: string | null;
  name?: string;
  args?: string;
  ret?: string | number;
  note?: string;
  explanation?: string;
  beginner_explanation?: string;
}

export interface TraceStats {
  total_accesses: number;
  l1_hits: number;
  l1_misses: number;
  l2_hits: number;
  ram_fetches: number;
  hit_rate: number;
  miss_rate: number;
  num_sets: number;
  ways: number;
  line_size: number;
  l1_size: number;
  l2_size: number;
  region_counts: {
    heap: number;
    stack: number;
    globals: number;
  };
}

export interface CallFrameInfo {
  name: string;
  args: string;
  addr: string;
  line: number;
}

export interface Matrix2DInfo {
  name: string;
  rows: number;
  cols: number;
  values: string[][];
  base_addr: string;
}

export interface BstNodeInfo {
  addr: string;
  val: number;
  L: string | null;
  R: string | null;
}

export interface BstInfo {
  root_addr: string | null;
  stack_addr: string;
  nodes: BstNodeInfo[];
}

export interface HashNodeInfo {
  addr: string;
  key: string;
  val: number | null;
  next: string | null;
}

export interface HashBucketInfo {
  idx: number;
  addr: string;
  head: string | null;
  chain: HashNodeInfo[];
}

export interface LinkedListNodeInfo {
  label?: string;
  addr: string;
  data: number;
  next: string | null;
  is_curr: boolean;
}

export interface LinkedListInfo {
  curr_addr: string | null;
  nodes: LinkedListNodeInfo[];
}

export interface GdbStep {
  line: number | null;
  locals: Record<string, { kind: string; value?: string; values?: string[]; count?: number }>;
  frames: CallFrameInfo[];
  matrix_2d: Matrix2DInfo | null;
  bst: BstInfo | null;
  hash_table: { buckets: HashBucketInfo[] } | null;
  linked_list: LinkedListInfo | null;
}

export interface RunResponse {
  ok: boolean;
  run_id?: string;
  tracer_mode?: string;
  warnings?: string[];
  compiler_stderr?: string;
  stdout?: string;
  stderr?: string;
  exit_code?: number;
  real_time_ms?: number;
  perf?: Record<string, number> | null;
  stats?: TraceStats;
  timeline?: MemOrCacheEvent[];
  gdb_steps?: GdbStep[];
  stage?: string;
  error?: string;
}

export interface DemoQuiz {
  question: string;
  options: string[];
  answer: number;
  explanation: string;
}

export interface DemoItem {
  id: string;
  title: string;
  file: string;
  view?: 'memory' | 'call_frames' | 'matrix_2d' | 'bst_tree' | 'hash_table';
  description: string;
  code: string;
  stack_code?: string;
  quiz: DemoQuiz;
}

export interface HealthResponse {
  status: string;
  os: string;
  tools: {
    gcc: boolean;
    valgrind: boolean;
    strace: boolean;
    perf: boolean;
    addr2line: boolean;
  };
  notes: string[];
}
