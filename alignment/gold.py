# Hand-labeled anchors for the reinforcement_learning lecture (Autumn 2026, Panopto time).
# Format: trace step index -> time (m:ss or h:mm:ss) when the professor STARTS talking about that step.
# Convention: the timestamp of the transcript segment in which he first starts on that step's content.
# Two independent annotation passes (agreed within 10s on 111/114; 101/114 exact); all 13 differences
# were adjudicated against the transcript.
GOLD = {
    2: "8:19",     # Last unit: MDPs
    3: "8:36",     # This unit: RL
    6: "9:00",     # MDP definition
    12: "9:35",    # discount factor
    13: "10:02",   # FlakyTramMDP example
    17: "10:36",   # MDP graph
    18: "11:10",   # what does a solution look like
    19: "11:19",   # policy
    22: "11:43",   # rollout definition
    23: "12:09",   # generate_rollout
    25: "12:34",   # deterministic policy, random transitions
    26: "12:42",   # utility
    27: "13:07",   # value
    28: "13:32",   # two computations
    31: "14:05",   # ## Policy evaluation
    35: "14:49",   # recurrence
    40: "15:47",   # policy_evaluation animation
    41: "16:06",   # ## Value iteration
    48: "17:41",   # optimal policy argmax
    52: "18:02",   # value_iteration animation
    53: "18:43",   # can we find optimal policy without the MDP
    57: "19:03",   # RL setting
    63: "20:11",   # intuitively, a good agent...
    65: "21:19",   # terminology
    67: "21:35",   # LM agents
    68: "22:40",   # metaphor for life
    71: "23:34",   # in this lecture we assume
    74: "24:06",   # partially observable
    75: "25:38",   # define an environment
    79: "25:45",   # simplest agent
    83: "26:14",   # agent.get_action
    87: "26:34",   # agent.incorporate_feedback
    91: "27:11",   # roll out the agent
    136: "29:29",  # agent never sees the MDP
    137: "29:51",  # generate many rollouts
    144: "30:18",  # leaderboard
    145: "30:34",  # StaticAgent does nothing
    147: "30:59",  # policy vs agent
    151: "31:27",  # how should we perform this update
    158: "33:21",  # what makes RL hard
    162: "33:50",  # model-based RL stages
    167: "34:59",  # exploration policy
    182: "35:48",  # balance explore/exploit
    185: "36:08",  # define the agent (diagram)
    187: "36:46",  # ModelBasedRL(...)
    200: "37:36",  # get_action
    209: "38:14",  # incorporate_feedback
    220: "39:56",  # Stage 1 exploration
    223: "40:29",  # true MDP
    225: "40:43",  # estimated MDP
    228: "41:52",  # more exploration -> closer
    230: "42:48",  # Stage 2 planning
    236: "43:46",  # optimal policy of the true MDP
    239: "44:01",  # estimated policy
    244: "44:38",  # Stage 3 exploitation
    248: "45:49",  # notes
    250: "46:13",  # explore/exploit not separate stages
    252: "46:43",  # summary of model-based RL
    254: "48:30",  # estimate optimal policy more directly?
    261: "48:57",  # previously in model-based RL
    268: "49:38",  # estimate Q_opt directly?
    269: "49:59",  # Q_act
    271: "50:30",  # key idea: roll out and average
    274: "50:47",  # rewards r0, r1, ...
    275: "50:53",  # define utility u_t
    279: "51:25",  # example rollout
    288: "52:04",  # recurrence between utilities
    293: "53:36",  # model-free MC update
    294: "54:10",  # update formula
    295: "55:19",  # learning rate
    296: "56:57",  # which policy to roll out
    298: "57:02",  # epsilon-greedy
    301: "57:49",  # model-free MC diagram
    308: "59:37",  # epsilon_decay
    310: "1:00:18",  # self.Q
    317: "1:01:00",  # get_action
    322: "1:01:31",  # incorporate_feedback
    340: "1:02:22",  # end of rollout -> updates
    342: "1:02:33",  # walk backwards
    346: "1:03:09",  # utility recurrence in code
    347: "1:03:35",  # num_updates
    367: "1:05:46",  # reset history
    371: "1:05:54",  # epsilon-greedy get_action
    377: "1:06:14",  # pi
    387: "1:06:38",  # run it for real
    390: "1:07:08",  # summary
    395: "1:07:48",  # only one rollout in life
    403: "1:08:46",  # key quantity Q_act
    404: "1:09:02",  # MC estimates from complete rollouts
    408: "1:09:20",  # SARSA: update as you roll out
    410: "1:09:29",  # bootstrapping
    412: "1:09:46",  # bootstrapping target
    416: "1:10:28",  # SARSA update
    418: "1:11:19",  # diagram
    420: "1:11:40",  # SARSA(...)
    436: "1:11:57",  # incorporate_feedback
    438: "1:12:12",  # next_action = get_action
    439: "1:12:45",  # utility target
    441: "1:13:02",  # update
    480: "1:13:46",  # try it out for real
    483: "1:14:33",  # summary
    487: "1:15:11",  # only current policy (on-policy)
    488: "1:15:35",  # estimate Q_opt directly?
    495: "1:16:17",  # SARSA vs Q-learning
    497: "1:16:30",  # Q-learning update
    499: "1:17:16",  # don't know the optimal policy
    501: "1:17:47",  # bootstrapping (Q-learning)
    505: "1:18:16",  # diagram
    516: "1:18:40",  # try_out_q_learning
    525: "1:19:20",  # next_action = self.pi
    582: "1:19:56",  # try it out for real
    585: "1:20:51",  # Q-learning summary
    589: "1:21:08",  # lecture summary
    596: "1:22:53",  # next time
}

# Steps whose onset is genuinely unclear (he never discusses them individually, or jumps around in the code).
AMBIGUOUS = {52, 254, 308, 340, 516, 525}
