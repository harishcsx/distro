# 5-minute demo script

Start the network (`docker compose up --build`, then http://localhost:8088; or `scripts/run_local.py --image-size 128` plus `npm run preview`, then http://127.0.0.1:5173). Use two browser windows: one as **platform admin**, one as **doctor**.

Each step can also run headless: `scripts/demo_scenario.py` (steps 1–2) and `scripts/feedback_scenario.py` (step 4).

## 0:00 – Network map (platform admin)

Sign in to **Irynt aggregator** as `admin`. The network map shows four nodes and the aggregator, with heartbeats. Point out the dataset counts: counts only, never images.

## 0:30 – Train (platform admin)

**Training** → strategy FedAvg, 3 rounds → **Start**. Switch to the **Network map**: model updates animate from the aggregator to each node and back. Each arrow is a weight update. The transfer log underneath lists bytes per transfer, and every entry is a model update. **Registry** → promote the last round to production.

## 1:30 – A rogue hospital (platform admin)

**Training** → enable **Simulate attack: label flip on hospital-c** → start 4 rounds. On **Security**, hospital-c is flagged in round 1 (update norm far outside the others, direction opposite to the median). Click **Quarantine**. The evidence goes to the audit log. Watch the next rounds: hospital-c is excluded and global AUROC recovers (measured: 0.743 in the poisoned round → 0.974 after quarantine). **Release** hospital-c afterwards.

## 2:30 – Emergency read (doctor)

Sign in to **Hospital A** as `doctor.a`. The worklist is sorted by AI urgency, with critical cases in red at the top. Press **E**: emergency mode shows the biggest image, the top 3 findings and the heatmap. Press **1–3** to switch which finding the heatmap explains, and **H** to hide or show it. Note the line *"Heatmap shows where the model looked, not proof of disease."*

## 3:15 – Correct and sign off (doctor)

Press **D** on a finding you disagree with. The panel confirms *"Your correction will improve the model in the next round"*. Press **S**, then **Enter**, to sign off. The report records the AI version, your changes and the time, and the next case opens. All of this works from the keyboard alone (**?** lists the shortcuts).

## 3:45 – Privacy evidence (hospital admin)

Sign in to **Hospital A** as `admin.a` → **Privacy verification**: the outbound traffic log has only model updates and scalar metrics, with zero image, DICOM or PHI payloads. Run the **membership-inference test** (measured attack AUC 0.43: about a coin flip). Download the **PDF compliance report**.

## 4:20 – Next round improves (platform admin + hospital admin)

Run one more round. On the hospital admin **Overview**, **Doctor feedback impact** shows the round that used the doctor's labels. Measured at hospital-c on synthetic data: local validation AUROC 0.905 → 0.942 after 30 sign-offs (this gain mixes one extra round with the new labels).

## 4:45 – Close

**Registry**: compare versions per class, then roll back to show it's one click. **Research** (`researcher` at the Research Institute): global test, XAI sanity checks and fairness slices.

> RadioFed is a clinical decision-support tool. Final diagnosis rests with a qualified clinician.
