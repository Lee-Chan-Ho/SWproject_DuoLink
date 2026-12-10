"""Qwen's sub-codebook heads already align with their per-head targets."""

ALIGNED_OBJECTIVE = "aligned-subcodebooks"


def align_subcodebook_loss(talker):
    from transformers.loss.loss_utils import ForCausalLMLoss

    def aligned_loss(logits, labels, vocab_size, **kwargs):
        return ForCausalLMLoss(logits, labels, vocab_size, shift_labels=labels.contiguous(), **kwargs)

    talker.code_predictor.loss_function = aligned_loss
