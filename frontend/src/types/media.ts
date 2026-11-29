import { z } from 'zod';
import { contextKeyShape, identifier } from './scene';

export const generationStatusSchema = z.enum([
  'QUEUED', 'CLAIMED', 'SUBMITTING', 'RUNNING', 'POSTPROCESSING', 'REVIEW_PENDING', 'READY',
  'SUBMISSION_UNKNOWN', 'RECONCILING', 'TIMED_OUT', 'FAILED', 'REJECTED', 'CANCELLED',
]);
export const imageJobRequestSchema = z.strictObject({
  ...contextKeyShape, request_id: identifier, context_id: identifier,
  purpose: z.enum(['BACKGROUND', 'CHARACTER', 'CHARACTER_VARIANT', 'EVENT', 'POSTPROCESS']),
  target_element_id: identifier, reference_asset_ids: z.array(identifier).default([]),
});
export const imageJobResultSchema = z.strictObject({
  ...contextKeyShape, job_id: identifier, context_id: identifier, status: generationStatusSchema,
  asset_ids: z.array(identifier), retryable: z.boolean(), last_error: z.string().nullable(),
  quality_review_id: identifier.nullable(), cancel_version: z.number().int().nonnegative(),
});
export type ImageJobRequest = z.infer<typeof imageJobRequestSchema>;
export type ImageJobResult = z.infer<typeof imageJobResultSchema>;
