# policy_gradient: human video annotation

Recording: https://stanford-pilot.hosted.panopto.com/Panopto/Pages/Viewer.aspx?id=f84d385a-47f1-4a23-8b87-b4c20169e8ef

Lecture date: 2026-10-20. Notes commit: `671532680c861e3bca6b3d61dd462b2e246735bd`.

Annotator: __________  Annotation date: __________

## Instructions

Watch the video and record when the professor first starts explaining the selected line. A highlight alone does not establish when explanation begins. Use the video player's original timestamp (`M:SS` or `H:MM:SS`); do not subtract the topic's start time or round to a caption boundary.

Use `clear`, `ambiguous`, or `not_discussed` for Status. Leave unreviewed rows as `pending`. For an ambiguous start, record your best estimate and an uncertainty range in Evidence / notes. For an undiscussed line, leave Start blank and explain why. Do not replace difficult samples with easier ones. If only a group of lines is explained together, note that explicitly.

Use the saved source file and the context below to identify lines; current online notes may have different line numbers. These samples are frozen before annotation, and contain no model predictions. An independent reviewer can fill the reviewer fields without seeing the first annotator's times, then disagreements can be adjudicated.

This worksheet is not a completed answer key. Do not copy blanks or pending samples into labels.json.

## Coverage

Selected 30 of 154 eligible distinct first-visit lines, spread across execution order. This is a reproducible coverage sample, not a random statistical sample or a guarantee of equal time intervals.

## 01: line 12 — prose (step 1, zero-based)

```text
  10
  11   def main():
  12 >     text("# Policy gradient")
  13       text(r"So far: learn the Q-values, then derive the policy")
  14       text("This unit: learn the policy directly")
```

Rendered text:

````text
# Policy gradient
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 02: line 36 — figure (step 7, zero-based)

```text
  34   def policy_gradient_motivation():
  35       text(r"Model-based: estimate the MDP $\to$ $\hat Q(s, a)$ $\to$ policy $\pi(s)$")
  36 >     image("images/rl-model-based.svg", width=600)
  37       text(r"Value-based: estimate Q-values $\hat Q(s, a)$ $\to$ policy $\pi(s)$")
  38       image("images/rl-q-learning.svg", width=600)
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 03: line 43 — prose (step 12, zero-based)

```text
  41       image("images/rl-policy-gradient.svg", width=600)
  42
  43 >     text(r"Think of the policy as a classifier (input $s$ $\to$ output $a$).")
  44       text("Recall that a classifier is hard to optimize directly (the zero-one loss has zero gradient almost everywhere)")
  45       text(r"...so we instead optimize a probabilistic classifier $\pi_\theta(a \mid s)$ (a distribution over actions $a$ given state $s$).")
```

Rendered text:

````text
Think of the policy as a classifier (input $s$ $\to$ output $a$).
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 04: line 51 — prose (step 19, zero-based)

```text
  49       text("If we had demonstrations of a good policy, it'd be easy.")
  50
  51 >     text("Example: flaky tram MDP")
  52       mdp = FlakyTramMDP(num_locs=6, failure_prob=0.1)  # @stepover
  53       graph(draw_mdp_graph(mdp))  # @stepover
```

Rendered text:

````text
Example: flaky tram MDP
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 05: line 58 — code (step 25, zero-based)

```text
  56       rollout = Rollout(steps=[  # @inspect rollout
  57           Step(action="walk", prob=1, reward=-1, state=2),
  58 >         Step(action="walk", prob=1, reward=-1, state=3),
  59           Step(action="tram", prob=1, reward=-2, state=6),
  60       ], discount=1)
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 06: line 64 — code (step 32, zero-based)

```text
  62       examples = [  # @inspect examples
  63           Example(input=1, output="walk"),
  64 >         Example(input=2, output="walk"),
  65           Example(input=3, output="tram"),
  66       ]
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 07: line 70 — prose (step 37, zero-based)

```text
  68       text("This is called **imitation learning**.")
  69
  70 >     text("Examples:")
  71       text("- Robotics: teleoperation")
  72       image("https://news.stanford.edu/__data/assets/image/0028/134857/mobilealoha_2.jpg", width=200)
```

Rendered text:

````text
Examples:
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 08: line 75 — prose (step 42, zero-based)

```text
  73       text("- Math: human-written solutions to math problems")
  74       text("  * Problem: *What is the sum of the first 100 positive integers?*")
  75 >     text(r"  * Solution: *Pair up the numbers: $1 + 100 = 2 + 99 = \cdots = 50 + 51 = 101$. There are $50$ pairs, so the sum is $50 \cdot 101 = 5050$.*")
  76
  77
```

Rendered text:

````text
* Solution: *Pair up the numbers: $1 + 100 = 2 + 99 = \cdots = 50 + 51 = 101$. There are $50$ pairs, so the sum is $50 \cdot 101 = 5050$.*
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 09: line 90 — prose (step 50, zero-based)

```text
  88
  89       text("Suppose we have a rollout (trajectory, episode):")
  90 >     text(r"$\tau = (s_0, a_0, r_0, s_1, a_1, r_1, s_2, a_2, r_2, s_3)$")
  91       rollout = Rollout(steps=[  # @inspect rollout
  92           Step(action="walk", prob=1, reward=-1, state=2),
```

Rendered text:

````text
$\tau = (s_0, a_0, r_0, s_1, a_1, r_1, s_2, a_2, r_2, s_3)$
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 10: line 95 — code (step 56, zero-based)

```text
  93           Step(action="walk", prob=1, reward=-1, state=3),
  94           Step(action="tram", prob=1, reward=-2, state=6),
  95 >     ], discount=1)
  96       text(r"Each rollout has a utility $u(\tau) = r_0 + \gamma r_1 + \gamma^2 r_2$.")
  97
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 11: line 101 — prose (step 62, zero-based)

```text
  99       text(r"$p_\theta(\tau) = \pi_\theta(a_0 \mid s_0) \, T(s_0, a_0, s_1) \, \pi_\theta(a_1 \mid s_1) \, T(s_1, a_1, s_2) \, \pi_\theta(a_2 \mid s_2) \, T(s_2, a_2, s_3)$")
 100       text("Components:")
 101 >     text(r"- $s_0 = s_\text{start}$: start state")
 102       text(r"- $\pi_\theta(a_t \mid s_t)$: policy (depends on $\theta$)")
 103       text(r"- $T(s_t, a_t, s_{t+1})$: transition probabilities (doesn't depend on $\theta$)")
```

Rendered text:

````text
- $s_0 = s_\text{start}$: start state
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 12: line 109 — prose (step 68, zero-based)

```text
 107
 108       text(r"Let's just take the gradient of $V(\theta)$ with respect to $\theta$:")
 109 >     text(r"$\displaystyle \nabla_\theta V(\theta) = \nabla_\theta \mathbb E_{\tau \sim p_\theta}[u(\tau)]$")
 110       text(r"$\displaystyle \phantom{\nabla_\theta V(\theta)} = \nabla_\theta \sum_\tau p_\theta(\tau) u(\tau)$")
 111       text(r"$\displaystyle \phantom{\nabla_\theta V(\theta)} = \sum_\tau \nabla_\theta p_\theta(\tau) u(\tau)$")
```

Rendered text:

````text
$\displaystyle \nabla_\theta V(\theta) = \nabla_\theta \mathbb E_{\tau \sim p_\theta}[u(\tau)]$
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 13: line 114 — prose (step 73, zero-based)

```text
 112       text(r"$\displaystyle \phantom{\nabla_\theta V(\theta)} = \sum_\tau p_\theta(\tau) \nabla_\theta \log p_\theta(\tau) u(\tau)$ (since $\nabla_\theta \log p_\theta(\tau) = \frac{\nabla_\theta p_\theta(\tau)}{p_\theta(\tau)}$)")
 113       text(r"$\displaystyle \phantom{\nabla_\theta V(\theta)} = \mathbb E_{\tau \sim p_\theta}[\nabla_\theta \log p_\theta(\tau) u(\tau)]$")
 114 >     text("This is the **policy gradient theorem (identity)**.")
 115
 116       text(r"Whenever you see $\mathbb E_{\tau \sim p_\theta}[\cdots]$, you can replace it with a sample $\tau \sim p_\theta$ (i.e., do a rollout)...")
```

Rendered text:

````text
This is the **policy gradient theorem (identity)**.
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 14: line 121 — prose (step 78, zero-based)

```text
 119
 120       text("Breaking down the gradient:")
 121 >     text(r"- $\displaystyle \log p_\theta(\tau) = \sum_t \log \pi_\theta(a_t \mid s_t) + \sum_t \log T(s_t, a_t, s_{t+1})$")
 122       text(r"- The transitions $T$ don't depend on $\theta$, so their gradient is zero (we don't need to know the MDP!):")
 123       text(r"$\displaystyle \nabla_\theta J(\theta, \tau) = u(\tau) \sum_t \nabla_\theta \log \pi_\theta(a_t \mid s_t)$")
```

Rendered text:

````text
- $\displaystyle \log p_\theta(\tau) = \sum_t \log \pi_\theta(a_t \mid s_t) + \sum_t \log T(s_t, a_t, s_{t+1})$
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 15: line 128 — prose (step 83, zero-based)

```text
 126
 127       text("Intuition:")
 128 >     text("- Imitation learning on the agent's own rollouts, weighted by their utility.")
 129       text(r"- If $u(\tau) \in \\{0, 1\\}$ (failure/success), then this is just imitation learning on the agent's own successful rollouts.")
 130
```

Rendered text:

````text
- Imitation learning on the agent's own rollouts, weighted by their utility.
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 16: line 135 — prose (step 89, zero-based)

```text
 133       graph(draw_rollout_graph(mdp, rollout))  # @stepover
 134       text(r"$u(\tau) = -1 - 1 - 2 = -4$")
 135 >     text(r"$\displaystyle \nabla_\theta J(\theta, \tau) = -4 \big(\nabla_\theta \log \pi_\theta(\text{walk} \mid 1) + \nabla_\theta \log \pi_\theta(\text{walk} \mid 2) + \nabla_\theta \log \pi_\theta(\text{tram} \mid 3)\big)$")
 136
 137       text("Summary:")
```

Rendered text:

````text
$\displaystyle \nabla_\theta J(\theta, \tau) = -4 \big(\nabla_\theta \log \pi_\theta(\text{walk} \mid 1) + \nabla_\theta \log \pi_\theta(\text{walk} \mid 2) + \nabla_\theta \log \pi_\theta(\text{tram} \mid 3)\big)$
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 17: line 19 — code (step 95, zero-based)

```text
  17       imitation_learning()
  18       policy_gradient_math()
  19 >     policy_gradient_implementation()
  20
  21       text("Summary:")
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 18: line 175 — code (step 102, zero-based)

```text
 173   class Reinforce(Agent):
 174       def __init__(self, num_locs: int, actions: list[str], valid_actions: Callable[[Any], list[str]], discount: float, learning_rate: float):
 175 >         self.num_locs = num_locs
 176           self.actions = actions  # All actions
 177           self.valid_actions = valid_actions  # The actions available in a given state (told by the environment)
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 19: line 180 — code (step 107, zero-based)

```text
 178           self.discount = discount
 179           self.learning_rate = learning_rate
 180 >         self.model = nn.Linear(self.num_locs, len(actions))
 181           self.optimizer = torch.optim.SGD(self.model.parameters(), lr=learning_rate)
 182
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 20: line 150 — prose (step 114, zero-based)

```text
 148       agent = Reinforce(num_locs=mdp.num_locs, actions=["walk", "tram"], valid_actions=mdp.actions, discount=1, learning_rate=0.01)
 149       text("Note that we don't need an explicit exploration policy...")
 150 >     text(r"...because the stochastic policy $\pi_\theta(a \mid s)$ gives us exploration.")
 151
 152       text("Let's try a rollout:")
```

Rendered text:

````text
...because the stochastic policy $\pi_\theta(a \mid s)$ gives us exploration.
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 21: line 210 — code (step 120, zero-based)

```text
 208           logits = self.model(phi)  # @inspect logits
 209           # Only consider valid actions
 210 >         logits = self.mask_invalid_actions(state, logits)  # @inspect logits @stepover
 211
 212           # Sample from the distribution given by the logits
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 22: line 154 — code (step 126, zero-based)

```text
 152       text("Let's try a rollout:")
 153       agent.get_action(state=1)
 154 >     agent.incorporate_feedback(state=1, action="walk", reward=-1, next_state=2, is_end=False)
 155       agent.get_action(state=2)
 156       agent.incorporate_feedback(state=2, action="tram", reward=-2, next_state=2, is_end=False)  # Tram broke down
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 23: line 155 — code (step 134, zero-based)

```text
 153       agent.get_action(state=1)
 154       agent.incorporate_feedback(state=1, action="walk", reward=-1, next_state=2, is_end=False)
 155 >     agent.get_action(state=2)
 156       agent.incorporate_feedback(state=2, action="tram", reward=-2, next_state=2, is_end=False)  # Tram broke down
 157       agent.get_action(state=2)
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 24: line 160 — code (step 178, zero-based)

```text
 158       agent.incorporate_feedback(state=2, action="walk", reward=-1, next_state=3, is_end=False)
 159       agent.get_action(state=3)
 160 >     agent.incorporate_feedback(state=3, action="tram", reward=-2, next_state=6, is_end=True)
 161
 162       text("Now let's run this agent for multiple rollouts:")
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 25: line 237 — code (step 188, zero-based)

```text
 235
 236                   # Compute cross-entropy loss for state -> action (= -log π_θ(a_t | s_t))
 237 >                 phi = self.phi(state)  # @inspect phi @stepover
 238                   logits = self.mask_invalid_actions(state, self.model(phi))  # @inspect logits @stepover
 239                   cross_entropy = nn.CrossEntropyLoss()  # @inspect cross_entropy
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 26: line 244 — code (step 218, zero-based)

```text
 242
 243               # Update parameters
 244 >             self.optimizer.zero_grad()
 245               loss.backward()
 246               self.optimizer.step()  # @inspect self
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 27: line 162 — prose (step 225, zero-based)

```text
 160       agent.incorporate_feedback(state=3, action="tram", reward=-2, next_state=6, is_end=True)
 161
 162 >     text("Now let's run this agent for multiple rollouts:")
 163       value = generate_rollouts_rl(mdp, agent, num_trials=50)  # @inspect value agent @stepover
 164       text(r"We can extract the agent's current policy $\pi_\theta(a \mid s)$:")
```

Rendered text:

````text
Now let's run this agent for multiple rollouts:
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 28: line 168 — prose (step 230, zero-based)

```text
 166       pi = {state: agent.pi(state) for state in states}  # @inspect pi @stepover
 167
 168 >     text("Summary:")
 169       text(r"- `get_action`: sample from the policy $\pi_\theta(a \mid s)$")
 170       text(r"- `incorporate_feedback`: at the end of the rollout $\tau$, update the parameters on each $(s_t, a_t)$, weighted by $u(\tau)$")
```

Rendered text:

````text
Summary:
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 29: line 23 — prose (step 236, zero-based)

```text
  21       text("Summary:")
  22       text("- Model-based: estimate the MDP")
  23 >     text("- Value-based: estimate Q-values")
  24       text("- Policy-based: estimate the policy")
  25
```

Rendered text:

````text
- Value-based: estimate Q-values
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 30: line 31 — prose (step 242, zero-based)

```text
  29       text("3. Update the parameters (e.g., by taking a gradient step)")
  30
  31 >     text("Next time: enhancements to reduce the variance of policy gradient")
  32
  33
```

Rendered text:

````text
Next time: enhancements to reduce the variance of policy gradient
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:
