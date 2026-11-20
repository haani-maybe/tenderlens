# %% [markdown]
# # TenderLens relevance fine-tune (QLoRA)
# Trains a small Qwen instruct model to answer `{"relevant": true|false}` for a firm-tender pair.
# Run on a free GPU (Kaggle or Colab T4). Upload `train.jsonl` and `val.jsonl` from `backend/sft/` first.
# Not run by the author on a GPU yet: library versions move fast, so if a cell errors, see the notes in each cell.

# %% Install (restart the runtime if the notebook asks you to)
# !pip install -q unsloth

# %% Settings
import json, os
from pathlib import Path

BASE_MODEL = "unsloth/Qwen2.5-3B-Instruct-bnb-4bit"   # smaller/faster: "unsloth/Qwen2.5-1.5B-Instruct-bnb-4bit"
MAX_SEQ = 1024
EPOCHS = 2
LEARNING_RATE = 2e-4
OUT_NAME = "tenderlens-relevance"

# Find the data: Kaggle puts uploads under /kaggle/input/<dataset>/, Colab under /content/.
CANDIDATES = [Path("/content"), Path("."), *Path("/kaggle/input").glob("*")]
DATA_DIR = next((p for p in CANDIDATES if (p / "train.jsonl").exists()), None)
assert DATA_DIR, "train.jsonl not found. Upload train.jsonl and val.jsonl (from backend/sft/)."
print("data in", DATA_DIR)

# %% Load the model in 4 bit and attach LoRA adapters (this is the "Q" and "LoRA" of QLoRA)
from unsloth import FastLanguageModel

model, tokenizer = FastLanguageModel.from_pretrained(BASE_MODEL, max_seq_length=MAX_SEQ, load_in_4bit=True)
model = FastLanguageModel.get_peft_model(
    model, r=16, lora_alpha=16, lora_dropout=0, bias="none",
    target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    use_gradient_checkpointing="unsloth", random_state=7,
)

# %% Data: each line is {"messages": [{"role": "user", ...}, {"role": "assistant", ...}]}
from datasets import load_dataset

raw = load_dataset("json", data_files={"train": str(DATA_DIR / "train.jsonl"), "val": str(DATA_DIR / "val.jsonl")})

def to_text(ex):
    return {"text": tokenizer.apply_chat_template(ex["messages"], tokenize=False, add_generation_prompt=False)}

ds = raw.map(to_text)
pos = sum('"relevant": true' in m[1]["content"] for m in raw["train"]["messages"])
print(len(ds["train"]), "train,", len(ds["val"]), "val;", f"{pos / len(ds['train']):.0%} of train is relevant")
print(ds["train"][0]["text"][-300:])

# %% Train. Loss is computed on the assistant answer only, not on the prompt.
from trl import SFTConfig, SFTTrainer
from unsloth import is_bfloat16_supported
from unsloth.chat_templates import train_on_responses_only

trainer = SFTTrainer(
    model=model, tokenizer=tokenizer, train_dataset=ds["train"], eval_dataset=ds["val"],
    args=SFTConfig(
        dataset_text_field="text", max_seq_length=MAX_SEQ,
        per_device_train_batch_size=8, gradient_accumulation_steps=2,
        num_train_epochs=EPOCHS, learning_rate=LEARNING_RATE, lr_scheduler_type="linear", warmup_ratio=0.05,
        fp16=not is_bfloat16_supported(), bf16=is_bfloat16_supported(),
        optim="adamw_8bit", weight_decay=0.01, seed=7,
        eval_strategy="epoch", logging_steps=10, report_to="none", output_dir="outputs",
    ),
)
trainer = train_on_responses_only(trainer, instruction_part="<|im_start|>user\n", response_part="<|im_start|>assistant\n")
stats = trainer.train()
print(stats.metrics)
# Watch train vs validation loss: validation going UP while train goes down means overfitting; use fewer epochs.

# %% Quick check on the validation split (the real test is `eval-classifier` on your hand labels later)
FastLanguageModel.for_inference(model)
tp = fp = fn = tn = bad = 0
for ex in raw["val"]:
    prompt = tokenizer.apply_chat_template(ex["messages"][:1], tokenize=False, add_generation_prompt=True)
    ids = tokenizer(prompt, return_tensors="pt").to("cuda")
    out = model.generate(**ids, max_new_tokens=12, do_sample=False)
    ans = tokenizer.decode(out[0][ids["input_ids"].shape[1]:], skip_special_tokens=True)
    gold = json.loads(ex["messages"][1]["content"])["relevant"]
    try:
        pred = json.loads(ans)["relevant"]
    except Exception:
        bad += 1; pred = False   # unusable answers count as a miss, same as eval-classifier
    tp += gold and pred; fn += gold and not pred; fp += (not gold) and pred; tn += (not gold) and not pred
print(f"val: TP {tp} FP {fp} FN {fn} TN {tn}, unusable {bad}")
print(f"recall {tp / max(tp + fn, 1):.2f}  precision {tp / max(tp + fp, 1):.2f}")

# %% Save the adapter, and export a 4-bit GGUF that Ollama can load
model.save_pretrained(f"{OUT_NAME}-lora"); tokenizer.save_pretrained(f"{OUT_NAME}-lora")
model.save_pretrained_gguf(f"{OUT_NAME}-gguf", tokenizer, quantization_method="q4_k_m")
print(os.listdir(f"{OUT_NAME}-gguf"))
# Unsloth writes the .gguf file and usually a `Modelfile` next to it. Download that whole folder.

# %% Zip for download
import shutil
shutil.make_archive(f"{OUT_NAME}-gguf", "zip", f"{OUT_NAME}-gguf")
shutil.make_archive(f"{OUT_NAME}-lora", "zip", f"{OUT_NAME}-lora")
print("Download", f"{OUT_NAME}-gguf.zip", "(and the -lora.zip as a backup).")
