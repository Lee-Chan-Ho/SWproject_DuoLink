import { describe, expect, it } from 'vitest';
import fixture from '../../contracts/fixtures/game-snapshot.json';
import { snapshotSchema } from '../src/types/game';
import { compositionSchema } from '../src/types/scene';

describe('shared A/B fixture contract', () => {
  it('validates the same fixture as the Python schema', () => {
    expect(snapshotSchema.parse(fixture).composition.logical_size.width).toBe(1920);
  });
  it('rejects a snapshot mixing two committed contexts', () => {
    const value = structuredClone(fixture); value.composition.context_id = 'wrong_context';
    expect(snapshotSchema.safeParse(value).success).toBe(false);
  });
  it('rejects duplicate elements, nonfinite placement and FULL_CG layer residue', () => {
    const duplicate = structuredClone(fixture.composition); duplicate.elements.push(duplicate.elements[0]);
    const nonfinite = structuredClone(fixture.composition); nonfinite.elements[0].x = NaN;
    const mode = { ...fixture.composition, render_mode: 'FULL_CG', full_cg_asset_id: 'event_cg' };
    for (const body of [duplicate, nonfinite, mode]) expect(compositionSchema.safeParse(body).success).toBe(false);
  });
});
