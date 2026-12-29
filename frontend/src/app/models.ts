/** The backend's JSON shapes (see backend/app/schemas.py). */
export type LabelType = 'wall' | 'door' | 'window' | 'slab' | 'column';
export type SizeField = 'thickness_mm' | 'height_mm' | 'width_mm';

export interface LabelDef {
  type: LabelType;
  wall_kind: 'external' | 'internal' | null;
  material: string | null;
  thickness_mm: number | null;
  height_mm: number | null;
  width_mm: number | null;
  /** Fields that were not written on the drawing and got a standard value. */
  assumed: string[];
}
export type Labels = Record<string, LabelDef>;
export type ModuleName =
  | 'brickwork' | 'slab' | 'doors_windows' | 'column' | 'foundation' | 'plinth_beam' | 'ground_floor' | 'lintel' | 'roof_beam'
  | 'plaster' | 'floor_tiles' | 'wall_finish' | 'wiring';
export interface ModuleChoice {
  name: ModuleName;
  use: boolean;
  reason: string;
  chosen_by: 'gemma' | 'rule';
}

interface Item {
  label: string;
  confidence: number;
  sheet: string | null;
}
export interface WallItem extends Item {
  length_mm: number | null;
  source_text: string;
}
export interface OpeningItem extends Item {
  count: number | null;
  /** The tag of the wall it sits in. */
  wall: string | null;
}
export interface ColumnItem extends Item {
  count: number | null;
}
export interface RoomItem {
  name: string;
  confidence: number;
  sheet: string | null;
}
export interface SlabItem extends Item {
  length_mm: number | null;
  width_mm: number | null;
  area_m2: number | null;
}

export interface Extraction {
  scale_note: string;
  warnings: string[];
  walls: WallItem[];
  openings: OpeningItem[];
  slabs: SlabItem[];
  columns: ColumnItem[];
  rooms: RoomItem[];
}
/** A drawing that was read. */
export interface Sheet {
  id: string;
  name: string;
  file: string;
  /** Only for PDFs, like `pages`, the number of pages in the file. */
  page: number | null;
  pages: number | null;
  kind: string;
  summary: string;
  steps: string[];
  work: ModuleChoice[];
  floor_level: 'ground' | 'upper' | 'unknown';
  /** Symbols counted on the drawing; null if there are none. */
  electrical_points: number | null;
  image: string;
}
export interface Project {
  extraction: Extraction;
  /** The tags of every file. */
  file_labels: Record<string, Labels>;
  sheets: Sheet[];
}

export interface SheetProgress {
  id: string;
  name: string;
  file: string;
  /** Only for PDFs, like `pages`, the number of pages in the file. */
  page: number | null;
  pages: number | null;
  state: 'waiting' | 'reading' | 'done' | 'failed';
  percent: number;
  /** What is happening now, e.g. "Reading walls: W1, 9000 mm". */
  activity: string;
  found: { tags: number; walls: number; openings: number; slabs: number };
  /** Why it could not be read. */
  error: string;
}

/** The queue. `project` holds the drawings read so far. */
export interface ReadJob {
  status: 'running' | 'done';
  sheets: SheetProgress[];
  project: Project | null;
}

export type Rates = Record<string, number | null>;
export type Norms = Record<string, number | number[]>;
/** Sizes that are not on the drawings. All are numbers, except `wall_finish`. */
export type Assumptions = Record<string, number | string | null>;
export interface Defaults {
  rates: Rates;
  norms: Norms;
  assumptions: Assumptions;
  standard_sizes: { column: Record<SizeField, number> };
}

export interface QuantitiesRequest {
  extraction: Extraction & Pick<Sheet, 'floor_level' | 'electrical_points'>;
  labels: Labels;
  rates: Record<string, number>;
  modules: ModuleName[];
  assumptions: Assumptions;
}
/** What one module costs, before the quantities of the bill are rounded. */
export interface WorkItem {
  module: ModuleName;
  group: string;
  measure: number;
  unit: string;
  amount: number;
}
export interface Boq {
  items: { item: string; unit: string; qty: number; rate: number; amount: number }[];
  works: WorkItem[];
  breakdown: Record<string, number>;
  total_cost: number;
}
