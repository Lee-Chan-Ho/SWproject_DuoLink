import {z} from 'zod';
export const timelineEntrySchema=z.strictObject({
 order:z.number().int().nonnegative(),turn_id:z.string(),
 kind:z.enum(['PLAYER','CHARACTER','NARRATION']),content:z.string(),
});
export const timelinePageSchema=z.strictObject({
 session_id:z.string(),state_version:z.number().int().nonnegative(),
 entries:z.array(timelineEntrySchema),next_before:z.number().int().nonnegative().nullable(),
});
export type TimelineEntry=z.infer<typeof timelineEntrySchema>;
