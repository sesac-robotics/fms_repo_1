"""Publication-ready static charts generated from actual local evaluation files."""

import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

R = Path(__file__).resolve().parents[1]
results = json.loads((R / 'evaluation/comparison.json').read_text())
for method, record in results.items():
    matrix = np.array(record['confusion_matrix'])
    fig, ax = plt.subplots(figsize=(7, 6))
    im = ax.imshow(matrix, cmap='Blues')
    fig.colorbar(im, ax=ax)
    names = ['red', 'off', 'left yellow', 'right yellow', 'background']
    ax.set_xticks(range(5), names, rotation=35, ha='right')
    ax.set_yticks(range(5), names)
    ax.set_xlabel('Predicted')
    ax.set_ylabel('Reference (automatic labels)')
    ax.set_title(method + ' | Development retest (reused split)')
    for i in range(5):
        for j in range(5):
            ax.text(
                j,
                i,
                str(matrix[i, j]),
                ha='center',
                va='center',
                color='white' if matrix[i, j] > matrix.max() / 2 else 'black',
            )
    fig.tight_layout()
    fig.savefig(R / f'evaluation/confusion_{method}.png', dpi=160)
    plt.close(fig)
fig, ax = plt.subplots(figsize=(8, 4))
methods = list(results)
x = np.arange(len(methods))
ax.bar(x - 0.2, [results[m]['macro_f1'] for m in methods], 0.4, label='Macro F1')
ax.bar(x + 0.2, [results[m]['mAP50'] for m in methods], 0.4, label='mAP50')
ax.set_xticks(x, methods)
ax.set_ylim(0, 1.05)
ax.legend()
ax.set_title('Development retest; reused time split and automatic reference')
fig.tight_layout()
fig.savefig(R / 'evaluation/method_comparison.png', dpi=160)
plt.close(fig)
rows = list(csv.DictReader((R / 'manifests/light_timeline.csv').open()))
mapping = {
    'unknown': -1,
    'no_tail': -1,
    'red_light': 0,
    'light_off': 1,
    'left_yellow': 2,
    'right_yellow': 3,
}
fig, ax = plt.subplots(figsize=(13, 3))
ax.scatter(
    [float(q['timestamp']) for q in rows],
    [mapping[q['observed_light_state']] for q in rows],
    s=2,
)
ax.set_yticks(
    [-1, 0, 1, 2, 3],
    ['unresolved / no tail', 'red', 'off', 'left yellow', 'right yellow'],
)
ax.set_xlabel('Derived time (s), nominal 15 FPS')
ax.set_title('Observed states; gaps are not forced labels')
fig.tight_layout()
fig.savefig(R / 'preview/light_timeline.png', dpi=160)
plt.close(fig)
