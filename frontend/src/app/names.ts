import { ModuleName } from './models';

/** How sure it is that a kind of work belongs to a drawing. */
export type Mark = 'Seen' | 'Implied' | 'Assumed';

export const MODULES: Record<ModuleName, [name: string, mark: Mark]> = {
  brickwork: ['Brick walls', 'Seen'],
  slab: ['Concrete slab', 'Seen'],
  doors_windows: ['Doors and windows', 'Seen'],
  column: ['Columns and their footings', 'Seen'],
  foundation: ['Foundation', 'Implied'],
  plinth_beam: ['Plinth beam', 'Implied'],
  ground_floor: ['Ground floor filling and concrete', 'Implied'],
  lintel: ['Lintels over doors and windows', 'Implied'],
  roof_beam: ['Beams under the slab', 'Implied'],
  plaster: ['Plaster', 'Assumed'],
  floor_tiles: ['Floor tiles and skirting', 'Assumed'],
  wall_finish: ['Paint or whitewash', 'Assumed'],
  wiring: ['Electrical wiring', 'Assumed'],
};

export const RATES: Record<string, [name: string, unit: string]> = {
  brick_per_nos: ['Bricks', 'each'],
  cement_per_bag: ['Cement', 'per bag'],
  sand_per_m3: ['Sand', 'per m³'],
  aggregate_per_m3: ['Aggregate', 'per m³'],
  steel_per_kg: ['Steel', 'per kg'],
  door_per_nos: ['Doors', 'each'],
  window_per_nos: ['Windows', 'each'],
  filling_per_m3: ['Filling', 'per m³'],
  tile_per_m2: ['Floor tiles', 'per m²'],
  paint_per_m2: ['Putty and paint', 'per m²'],
  whitewash_per_m2: ['Whitewash', 'per m²'],
  wire_per_m: ['Electric wire', 'per m'],
  conduit_per_m: ['Conduit', 'per m'],
  point_fittings_per_nos: ['Switches and boxes', 'per point'],
  distribution_board_per_nos: ['Distribution board', 'each'],
};

export const ASSUMPTIONS: Record<string, [name: string, unit: string]> = {
  footing_width_external_mm: ['Footing width, outer walls', 'mm'],
  footing_width_internal_mm: ['Footing width, inner walls', 'mm'],
  footing_thickness_mm: ['Footing thickness', 'mm'],
  foundation_depth_mm: ['Foundation depth below ground', 'mm'],
  foundation_wall_external_mm: ['Foundation wall thickness, outer', 'mm'],
  foundation_wall_internal_mm: ['Foundation wall thickness, inner', 'mm'],
  plinth_height_mm: ['Plinth height above ground', 'mm'],
  plinth_beam_width_mm: ['Plinth beam width', 'mm'],
  plinth_beam_depth_mm: ['Plinth beam depth', 'mm'],
  floor_concrete_mm: ['Ground floor concrete', 'mm'],
  lintel_depth_mm: ['Lintel depth', 'mm'],
  lintel_bearing_mm: ['Lintel bearing on each side', 'mm'],
  roof_beam_width_mm: ['Roof beam width', 'mm'],
  roof_beam_depth_mm: ['Roof beam depth', 'mm'],
  column_footing_side_mm: ['Column footing side', 'mm'],
  column_footing_thickness_mm: ['Column footing thickness', 'mm'],
  plaster_mm: ['Plaster thickness', 'mm'],
  tile_bedding_mm: ['Mortar under the tiles', 'mm'],
  skirting_height_mm: ['Skirting height', 'mm'],
  wall_finish: ['Wall and ceiling finish', ''],
  points_per_room: ['Electrical points in a room', 'points'],
  wire_run_m: ['Wire run to a point', 'm'],
  wires_per_point: ['Wires to a point', 'wires'],
  wastage_percent: ['Wastage', '%'],
  tile_wastage_percent: ['Wastage of tiles', '%'],
};

export const NORMS: Record<string, string> = {
  bricks_per_m3: 'Bricks per m³ of brickwork',
  mortar_m3_per_m3_brickwork: 'Mortar per m³ of brickwork (m³)',
  mortar_cement_sand_ratio: 'Mortar mix, cement : sand',
  concrete_mix_ratio: 'Concrete mix, cement : sand : aggregate',
  dry_volume_factor_mortar: 'Dry volume factor, mortar',
  dry_volume_factor_concrete: 'Dry volume factor, concrete',
  cement_bag_m3: 'Volume of one cement bag (m³)',
  steel_kg_per_m3_slab: 'Steel per m³ of slab (kg)',
  lean_concrete_mix_ratio: 'Lean concrete mix, cement : sand : aggregate',
  steel_kg_per_m3_plinth_beam: 'Steel per m³ of plinth beam (kg)',
  steel_kg_per_m3_lintel: 'Steel per m³ of lintel (kg)',
  steel_kg_per_m3_roof_beam: 'Steel per m³ of roof beam (kg)',
  steel_kg_per_m3_column: 'Steel per m³ of column (kg)',
  steel_kg_per_m3_column_footing: 'Steel per m³ of column footing (kg)',
};

export const BREAKDOWN: [key: string, name: string, unit: string][] = [
  ['brickwork_gross_m3', 'Brickwork before openings', 'm³'],
  ['openings_deducted_m3', 'Doors and windows deducted', 'm³'],
  ['concrete_in_walls_m3', 'Concrete in the walls deducted', 'm³'],
  ['brickwork_m3', 'Brickwork', 'm³'],
  ['slab_area_m2', 'Slab area', 'm²'],
  ['slab_concrete_m3', 'Slab concrete', 'm³'],
  ['column_m3', 'Columns', 'm³'],
  ['column_footing_m3', 'Column footings', 'm³'],
  ['footing_m3', 'Wall footings', 'm³'],
  ['foundation_wall_m3', 'Foundation walls', 'm³'],
  ['plinth_beam_m3', 'Plinth beam', 'm³'],
  ['filling_m3', 'Filling', 'm³'],
  ['floor_concrete_m3', 'Ground floor concrete', 'm³'],
  ['lintel_m3', 'Lintels', 'm³'],
  ['roof_beam_m3', 'Roof beams', 'm³'],
  ['inside_area_m2', 'Floor area inside', 'm²'],
  ['floor_tiles_m2', 'Tiles and skirting', 'm²'],
  ['finish_area_m2', 'Walls and ceiling to finish', 'm²'],
];

const UNITS: Record<string, string> = { m3: 'm³', m2: 'm²' };
export const unitName = (unit: string): string => UNITS[unit] ?? unit;
