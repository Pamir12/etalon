#!/usr/bin/env python3
"""Дообучение модели распознавания речи на ваших роликах (голос спикера, словарь ремонта).

1. С каждого готового ролика копите данные:
     python3 learn.py dataset ролик.mp4 ролик_final.srt ~/kyrgyz_dataset
   (нужно хотя бы 30–60 минут речи, лучше больше; текст — уже проверенный)
2. Дообучение (нужен GPU NVIDIA или Mac M1+; на CPU очень долго):
     pip install torch transformers datasets accelerate soundfile librosa evaluate jiwer
     python3 finetune.py ~/kyrgyz_dataset --out ~/kyrgyz-whisper-etalon
3. Использование:
     python3 transcribe.py ролик.mp4 --model ~/kyrgyz-whisper-etalon

По умолчанию берётся the-cramer-project/AkylAI-STT-small (Whisper small, кыргызский, Apache-2.0):
он помещается в память обычного компьютера. Для лучшего качества: --base nineninesix/kyrgyz-whisper-medium.
"""
import argparse
from dataclasses import dataclass
from pathlib import Path


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("data", nargs="+", help="папки с metadata.csv (из learn.py dataset)")
    p.add_argument("--base", default="the-cramer-project/AkylAI-STT-small")
    p.add_argument("--out", default="kyrgyz-whisper-finetuned")
    p.add_argument("--epochs", type=float, default=5)
    p.add_argument("--lr", type=float, default=1e-5)
    p.add_argument("--batch", type=int, default=8)
    a = p.parse_args()

    import evaluate
    import torch
    from datasets import Audio, concatenate_datasets, load_dataset
    from transformers import (Seq2SeqTrainer, Seq2SeqTrainingArguments, WhisperForConditionalGeneration,
                              WhisperProcessor)

    parts = [load_dataset("audiofolder", data_dir=str(Path(d).expanduser()), split="train") for d in a.data]
    ds = concatenate_datasets(parts).cast_column("audio", Audio(sampling_rate=16000))
    ds = ds.train_test_split(test_size=0.1, seed=42) if len(ds) >= 20 else {"train": ds, "test": ds}
    print(f"Фрагментов: обучение {len(ds['train'])}, проверка {len(ds['test'])}")

    proc = WhisperProcessor.from_pretrained(a.base)
    model = WhisperForConditionalGeneration.from_pretrained(a.base)
    model.config.forced_decoder_ids = None
    model.generation_config.forced_decoder_ids = None

    def prep(b):
        au = b["audio"]
        b["input_features"] = proc.feature_extractor(au["array"], sampling_rate=16000).input_features[0]
        b["labels"] = proc.tokenizer(b["transcription"]).input_ids
        return b

    cols = ds["train"].column_names
    ds = {k: v.map(prep, remove_columns=cols) for k, v in ds.items()}

    @dataclass
    class Collator:
        def __call__(self, feats):
            batch = proc.feature_extractor.pad([{"input_features": f["input_features"]} for f in feats],
                                               return_tensors="pt")
            lab = proc.tokenizer.pad([{"input_ids": f["labels"]} for f in feats], return_tensors="pt")
            labels = lab["input_ids"].masked_fill(lab.attention_mask.ne(1), -100)
            if (labels[:, 0] == model.config.decoder_start_token_id).all():
                labels = labels[:, 1:]
            batch["labels"] = labels
            return batch

    wer = evaluate.load("wer")

    def metrics(pred):
        ids = pred.label_ids
        ids[ids == -100] = proc.tokenizer.pad_token_id
        p_str = proc.batch_decode(pred.predictions, skip_special_tokens=True)
        l_str = proc.batch_decode(ids, skip_special_tokens=True)
        return {"wer": 100 * wer.compute(predictions=p_str, references=l_str)}

    args = Seq2SeqTrainingArguments(
        output_dir=a.out, per_device_train_batch_size=a.batch, per_device_eval_batch_size=a.batch,
        learning_rate=a.lr, warmup_ratio=0.1, num_train_epochs=a.epochs, gradient_checkpointing=True,
        fp16=torch.cuda.is_available(), eval_strategy="epoch", save_strategy="epoch",
        save_total_limit=2, predict_with_generate=True, generation_max_length=225,
        load_best_model_at_end=True, metric_for_best_model="wer", greater_is_better=False,
        report_to=[], logging_steps=10,
    )
    trainer = Seq2SeqTrainer(model=model, args=args, train_dataset=ds["train"], eval_dataset=ds["test"],
                             data_collator=Collator(), compute_metrics=metrics, processing_class=proc)
    print("До обучения:", trainer.evaluate())
    trainer.train()
    print("После обучения:", trainer.evaluate())
    trainer.save_model(a.out)
    proc.save_pretrained(a.out)
    print(f"Готово: {a.out}\nИспользование: python3 transcribe.py ролик.mp4 --model {a.out}")


if __name__ == "__main__":
    main()
