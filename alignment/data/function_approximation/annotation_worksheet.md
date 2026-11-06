# function_approximation: human video annotation

Recording: https://stanford-pilot.hosted.panopto.com/Panopto/Pages/Viewer.aspx?id=f84d385a-47f1-4a23-8b87-b4c20169e8ef

Lecture date: 2026-10-20. Notes commit: `671532680c861e3bca6b3d61dd462b2e246735bd`.

Annotator: __________  Annotation date: __________

## Instructions

Watch the video and record when the professor first starts explaining the selected line. A highlight alone does not establish when explanation begins. Use the video player's original timestamp (`M:SS` or `H:MM:SS`); do not subtract the topic's start time or round to a caption boundary.

Use `clear`, `ambiguous`, or `not_discussed` for Status. Leave unreviewed rows as `pending`. For an ambiguous start, record your best estimate and an uncertainty range in Evidence / notes. For an undiscussed line, leave Start blank and explain why. Do not replace difficult samples with easier ones. If only a group of lines is explained together, note that explicitly.

Use the saved source file and the context below to identify lines; current online notes may have different line numbers. These samples are frozen before annotation, and contain no model predictions. An independent reviewer can fill the reviewer fields without seeing the first annotator's times, then disagreements can be adjudicated.

This worksheet is not a completed answer key. Do not copy blanks or pending samples into labels.json.

## Coverage

Selected 30 of 217 eligible distinct first-visit lines, spread across execution order. This is a reproducible coverage sample, not a random statistical sample or a guarantee of equal time intervals.

## 01: line 15 — prose (step 1, zero-based)

```text
  13
  14   def main():
  15 >     text("# Function approximation")
  16       text("Last time: **tabular** reinforcement learning")
  17       text(r"- States are simple (e.g., locations $1, \dots, N$)")
```

Rendered text:

````text
# Function approximation
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 02: line 23 — code (step 8, zero-based)

```text
  21       text("- Can't enumerate all of them")
  22
  23 >     review_rl()
  24
  25       function_approximation()
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 03: line 40 — prose (step 16, zero-based)

```text
  38       graph(draw_mdp_graph(mdp))  # @stepover
  39
  40 >     text("**Agent**: RL algorithm")
  41       policy = partial(walk_tram_policy, mdp.num_locs)
  42       agent = QLearning(exploration_policy=policy, epsilon=0.4, discount=1)
```

Rendered text:

````text
**Agent**: RL algorithm
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 04: line 49 — code (step 24, zero-based)

```text
  47       action = agent.get_action(state=2)  # @inspect action
  48       agent.incorporate_feedback(state=2, action="walk", reward=-1, next_state=3, is_end=False)
  49 >     action = agent.get_action(state=3)  # @inspect action
  50       agent.incorporate_feedback(state=3, action="tram", reward=-2, next_state=6, is_end=True)
  51       text(r"Each rollout has a utility $u = r_0 + \gamma r_1 + \gamma^2 r_2 + \cdots$ (discounted sum of rewards).")  # @clear action
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 05: line 58 — prose (step 31, zero-based)

```text
  56
  57       text("Agent goal: take actions to maximize value 🏆")
  58 >     text("- Need balance exploration and exploitation")
  59
  60       text("To model or not to model?")
```

Rendered text:

````text
- Need balance exploration and exploitation
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 06: line 68 — prose (step 39, zero-based)

```text
  66       text(r"- $\hat Q_\text{act}(s, a)$: value of taking action $a$ in state $s$, and then following current policy `get_action`")
  67       image("images/rl-model-free.svg", width=600)
  68 >     text(r"- $\hat Q_\text{opt}(s, a)$: value of taking action $a$ in state $s$, and then following the optimal policy")
  69       image("images/rl-q-learning.svg", width=600)
  70
```

Rendered text:

````text
- $\hat Q_\text{opt}(s, a)$: value of taking action $a$ in state $s$, and then following the optimal policy
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 07: line 77 — prose (step 46, zero-based)

```text
  75
  76       text(r"The agent acts according to a policy $\pi_\text{act}$ (e.g., $\epsilon$-greedy) to generate rollouts...")
  77 >     text("...and estimates the Q-values of some policy:")
  78       text(r"- On-policy: estimate the Q-values of the acting policy, $\hat Q_\text{act}(s, a)$")
  79       text(r"- Off-policy: estimate the Q-values of a different policy (e.g., the optimal policy), $\hat Q_\text{opt}(s, a)$")
```

Rendered text:

````text
...and estimates the Q-values of some policy:
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 08: line 87 — prose (step 54, zero-based)

```text
  85       text("Model-free algorithms:")
  86       text(r"- Model-free Monte Carlo: estimate $\hat Q_\text{act}(s, a)$ from full rollouts (on-policy); $\text{target} = u_t$")
  87 >     text(r"- SARSA: estimate $\hat Q_\text{act}(s, a)$ as you roll out (on-policy, bootstrapping); $\text{target} = r_t + \gamma \hat Q_\text{act}(s_{t+1}, a_{t+1})$")
  88       text(r"- Q-learning: estimate $\hat Q_\text{opt}(s, a)$ (off-policy, bootstrapping); $\text{target} = r_t + \gamma \max_{a'} \hat Q_\text{opt}(s_{t+1}, a')$")
  89
```

Rendered text:

````text
- SARSA: estimate $\hat Q_\text{act}(s, a)$ as you roll out (on-policy, bootstrapping); $\text{target} = r_t + \gamma \hat Q_\text{act}(s_{t+1}, a_{t+1})$
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 09: line 96 — figure (step 61, zero-based)

```text
  94       text("Examples of states in real-world settings:")
  95       text("- State is an image (e.g., for learning a robot policy)")
  96 >     image("https://rail.eecs.berkeley.edu/datasets/bridge_release/raw/bridge_data_v1/berkeley/toykitchen2/put_potato_in_pot_cardboard_fence/2022-01-28_11-25-48/raw/traj_group0/traj13/images0/im_0.jpg", width=200)
  97       text("- State is a sentence (e.g., for solving math problems)")
  98       text("*Let $x,y$ and $z$ be positive real numbers that satisfy the following system of equations...*")
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 10: line 108 — prose (step 71, zero-based)

```text
 106
 107       text("Design decisions (same as supervised learning!):")
 108 >     text(r"1. What are the possible functions $Q_\theta(s, a)$? (hypothesis class)")
 109       text(r"2. How do we determine whether $Q_\theta(s, a)$ is good? (loss function)")
 110       text(r"3. How do we reduce the loss function? (optimization algorithm)")
```

Rendered text:

````text
1. What are the possible functions $Q_\theta(s, a)$? (hypothesis class)
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 11: line 117 — prose (step 78, zero-based)

```text
 115       text(r"- Or a multi-layer perceptron (MLP): $Q_\theta(s, a) = \text{MLP}_\theta(\phi(s, a)) = \alpha \cdot \sigma(W \phi(s, a))$")
 116
 117 >     text("Let's define the same environment as before:")
 118       mdp = FlakyTramMDP(num_locs=6, failure_prob=0.1)  # @stepover
 119       set_random_seed(2)
```

Rendered text:

````text
Let's define the same environment as before:
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 12: line 126 — code (step 85, zero-based)

```text
 124       text(r"- Indicator features: $\phi(s, a) = [\mathbf 1[s = 0, a = \text{walk}], \mathbf 1[s = 0, a = \text{tram}], \mathbf 1[s = 1, a = \text{walk}], \mathbf 1[s = 1, a = \text{tram}], \dots]$")
 125
 126 >     exploration_policy = partial(walk_tram_policy, mdp.num_locs)
 127       agent = IndicatorLinearQLearning(num_locs=mdp.num_locs,
 128                                        actions=["walk", "tram"], valid_actions=mdp.actions,
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 13: line 260 — code (step 95, zero-based)

```text
 258           self.actions = actions  # All actions
 259           self.valid_actions = valid_actions  # The actions available in a given state (told by the environment)
 260 >         self.num_features = self.get_num_features()  # @inspect self.num_features
 261
 262           self.exploration_policy = exploration_policy
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 14: line 267 — code (step 104, zero-based)

```text
 265           self.discount = discount
 266           self.learning_rate = learning_rate
 267 >         self.model = nn.Linear(self.num_features, 1, bias=False)  # Q_θ(s, a) = θ · φ(s, a)
 268           self.optimizer = torch.optim.SGD(self.model.parameters(), lr=learning_rate)
 269
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 15: line 135 — code (step 115, zero-based)

```text
 133       phi = agent.phi(state=1, action="walk")  # @inspect phi
 134       phi = agent.phi(state=1, action="tram")  # @inspect phi @stepover
 135 >     phi = agent.phi(state=2, action="walk")  # @inspect phi @stepover
 136       phi = agent.phi(state=2, action="tram")  # @inspect phi @stepover
 137       phi = agent.phi(state=6, action="tram")  # @inspect phi @stepover
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 16: line 286 — code (step 123, zero-based)

```text
 284
 285           # Pass it through the model
 286 >         value = self.model(phi)  # @inspect value
 287
 288           return value
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 17: line 147 — prose (step 134, zero-based)

```text
 145
 146       text("2. Loss function (squared loss):")
 147 >     text(r"On each $(s, a, r, s')$, define the target (treated as a constant, not differentiated):")
 148       text(r"$\displaystyle \text{target} = r + \gamma \max_{a' \in \text{Actions}(s')} Q_\theta(s', a')$ (just $r$ if $s'$ is an end state)")
 149       text(r"$\displaystyle \text{Loss}(\theta) = (Q_\theta(s, a) - \text{target})^2$")
```

Rendered text:

````text
On each $(s, a, r, s')$, define the target (treated as a constant, not differentiated):
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 18: line 155 — prose (step 141, zero-based)

```text
 153       text(r"$\displaystyle \nabla_\theta \text{Loss}(\theta) = 2 (Q_\theta(s, a) - \text{target}) \phi(s, a)$ for linear $Q_\theta$")
 154       text(r"$\displaystyle \theta \leftarrow \theta - \eta \nabla_\theta \text{Loss}(\theta)$")
 155 >     text(r"With indicator features $\phi(s, a)$, only the entry of $\theta$ for $(s, a)$ changes...exactly the tabular Q-learning update.")
 156
 157       text("Let's run a few steps in code:")
```

Rendered text:

````text
With indicator features $\phi(s, a)$, only the entry of $\theta$ for $(s, a)$ changes...exactly the tabular Q-learning update.
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 19: line 319 — code (step 152, zero-based)

```text
 317               next_action = self.pi(next_state)  # @inspect next_action @stepover
 318               # Treat the target as a constant (don't differentiate through it)
 319 >             target = reward + self.discount * self.Q(next_state, next_action).detach()  # @inspect target @stepover
 320
 321           # Compute predicted value
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 20: line 160 — code (step 160, zero-based)

```text
 158       agent.get_action(state=1)
 159       agent.incorporate_feedback(state=1, action="walk", reward=-1, next_state=2, is_end=False)
 160 >     agent.get_action(state=2)
 161       agent.incorporate_feedback(state=2, action="walk", reward=-1, next_state=3, is_end=False)
 162       agent.get_action(state=3)
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 21: line 165 — prose (step 194, zero-based)

```text
 163       agent.incorporate_feedback(state=3, action="tram", reward=-2, next_state=6, is_end=True)
 164
 165 >     text("Now let's run this agent for multiple rollouts:")
 166       value = cached(generate_rollouts_rl)(mdp, agent, num_trials=100)  # @inspect value agent @stepover
 167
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

## 22: line 175 — prose (step 202, zero-based)

```text
 173       graph(draw_mdp_graph(mdp, values=V, pi=pi))  # @stepover
 174
 175 >     text("Let's compare with the true values by solving the MDP:")
 176       result = value_iteration(mdp)  # @inspect result.values result.pi @animate
 177       text("It's in the ballpark, and more accurate for states that are visited more often.")
```

Rendered text:

````text
Let's compare with the true values by solving the MDP:
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 23: line 184 — prose (step 211, zero-based)

```text
 182       text("Now let's see where function approximation actually helps: a large number of states.")
 183       mdp = FlakyTramMDP(num_locs=256, failure_prob=0.1)  # @stepover
 184 >     text(r"Intuition: value of optimal policy should be $-O(\log_2 \text{num_locs})$")
 185
 186       text("**Tabular Q-learning**")
```

Rendered text:

````text
Intuition: value of optimal policy should be $-O(\log_2 \text{num_locs})$
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 24: line 194 — code (step 219, zero-based)

```text
 192
 193       text("Let's look at Q-values:")
 194 >     states = [state for state in range(1, mdp.num_locs + 1) if not mdp.is_end(state)]  # No actions in end states
 195       Q = {state: dict(tabular_agent.Q[state]) for state in states}  # state -> action -> Q-value @inspect Q @stepover
 196       num_visited = sum(1 for state in states if len(Q[state]) > 0)  # @inspect num_visited
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 25: line 203 — prose (step 228, zero-based)

```text
 201
 202       text("**Abstraction**: what really matters about a state?")
 203 >     text("This requires some domain knowledge.")
 204
 205       text(r"Intuition for tram problem: roughly how far you are matters.")
```

Rendered text:

````text
This requires some domain knowledge.
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 26: line 211 — code (step 252, zero-based)

```text
 209       agent = DoublingsLinearQLearning(num_locs=mdp.num_locs, actions=["walk", "tram"], valid_actions=mdp.actions,
 210                                        exploration_policy=policy, epsilon=0.4, epsilon_decay=0.95, discount=1, learning_rate=0.005)
 211 >     phi = agent.phi(state=4, action="tram")  # @inspect phi
 212       phi = agent.phi(state=5, action="tram")  # @inspect phi @stepover
 213       phi = agent.phi(state=6, action="tram")  # @inspect phi @stepover
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 27: line 214 — code (step 261, zero-based)

```text
 212       phi = agent.phi(state=5, action="tram")  # @inspect phi @stepover
 213       phi = agent.phi(state=6, action="tram")  # @inspect phi @stepover
 214 >     phi = agent.phi(state=7, action="tram")  # @inspect phi @stepover
 215       phi = agent.phi(state=256, action="tram")  # @inspect phi @stepover
 216       text(r"Only 4 parameters (instead of one Q-value per state-action pair)...")
```

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 28: line 223 — prose (step 269, zero-based)

```text
 221       states = [state for state in range(1, mdp.num_locs + 1) if not mdp.is_end(state)]  # No actions in end states
 222       pi = {state: agent.pi(state) for state in states}  # @inspect pi @stepover
 223 >     text(r"The learned policy: take the tram whenever possible (from $300$, the tram would go past the end, so walk).")
 224
 225       text("Question: as number of trials increases, which is better, indicator features or doubling features?")
```

Rendered text:

````text
The learned policy: take the tram whenever possible (from $300$, the tram would go past the end, so walk).
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 29: line 232 — prose (step 276, zero-based)

```text
 230       rollout = make_tram_rollout(actions=["walk", "walk", "tram", "walk", "tram", "walk", "tram", "walk", "tram", "tram", "walk", "tram", "tram"])  # @stepover
 231       graph(draw_rollout_graph(mdp, rollout))  # @stepover
 232 >     text(r"- Doubling features aren't fine-grained enough.")
 233       text("But doubling features are better when you have few samples.")
 234
```

Rendered text:

````text
- Doubling features aren't fine-grained enough.
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:

## 30: line 28 — prose (step 285, zero-based)

```text
  26       use_abstract_states()
  27
  28 >     text("Next time: learn the policy directly (policy gradient)")
  29
  30
```

Rendered text:

````text
Next time: learn the policy directly (policy gradient)
````

- Start:
- Status: pending
- Evidence / notes:
- Independent reviewer start / status:
- Adjudicated start / notes:
