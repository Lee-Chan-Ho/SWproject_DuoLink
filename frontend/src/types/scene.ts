import { z } from 'zod';

export const identifier = z.string().min(1).max(128).regex(/^[A-Za-z0-9_-]+$/);
const nonnegative = z.number().int().nonnegative();
const digest = z.string().regex(/^[a-f0-9]{64}$/);
export const contextKeyShape = {
  session_id: identifier, state_version: nonnegative,
  scene_id: identifier, scene_revision: nonnegative,
};
export const elementSchema = z.strictObject({
  element_id: identifier, asset_id: identifier,
  layer: z.enum(['BACKGROUND', 'BACK_EFFECT', 'CHARACTER', 'FOREGROUND', 'SCREEN_EFFECT']),
  anchor: z.enum(['center', 'bottom_center']),
  x: z.number().min(0).max(1), y: z.number().min(0).max(1),
  scale: z.number().positive(), reference_height: z.number().positive(),
  z_index: z.number().int(), visible: z.boolean(), intent_hash: digest.nullable().default(null),
});
export const compositionSchema = z.strictObject({
  ...contextKeyShape, schema_version: z.literal('1.1'), context_id: identifier,
  composition_id: identifier, composition_revision: z.number().int().positive(),
  render_mode: z.enum(['LAYERED', 'FULL_CG']),
  logical_size: z.strictObject({ width: z.literal(1920), height: z.literal(1080) }),
  elements: z.array(elementSchema), full_cg_asset_id: identifier.nullable(),
  pending_job_ids: z.array(identifier), fallback_used: z.boolean(),
}).refine(value => new Set(value.elements.map(item => item.element_id)).size === value.elements.length,
  'Duplicate element identifiers')
  .refine(value => value.render_mode === 'FULL_CG'
    ? value.full_cg_asset_id !== null && value.elements.length === 0
    : value.full_cg_asset_id === null && value.elements.some(item => item.layer === 'BACKGROUND'),
  'Render mode and elements do not match');

export const semanticSceneSchema = z.strictObject({
  ...contextKeyShape, location_id: identifier, time_of_day: z.string(),
  characters: z.array(z.strictObject({
    character_id: identifier, appearance_id: identifier, emotion: z.string(),
    outfit_id: identifier.nullable(), pose: z.string().nullable(),
  })),
  event_id: identifier.nullable(), ending_id: identifier.nullable(), generation_allowed: z.boolean(),
});

export type ContextKey = z.infer<z.ZodObject<typeof contextKeyShape>>;
export type SceneComposition = z.infer<typeof compositionSchema>;
export type CompositionElement = z.infer<typeof elementSchema>;
export type SemanticScene = z.infer<typeof semanticSceneSchema>;
