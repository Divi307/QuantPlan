/** The backend's JSON shapes (see backend/app/schemas.py). */
export type LabelType = 'wall' | 'door' | 'window' | 'slab';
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
  image: string;
}
export interface Project {
  extraction: Extraction;
  labels: Labels;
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
export interface Defaults {
  rates: Rates;
  norms: Norms;
}

export interface QuantitiesRequest {
  extraction: Extraction;
  labels: Labels;
  rates: Record<string, number>;
}
export interface Boq {
  items: { item: string; unit: string; qty: number; rate: number; amount: number }[];
  breakdown: Record<string, number>;
  total_cost: number;
}
