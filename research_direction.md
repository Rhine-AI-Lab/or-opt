## Problem Formulation: LLM-Guided Solver Steering

### Setting

Consider an optimization instance $I$ with a fixed mathematical formulation

$$
\mathcal{M}_I = (\mathcal{X}_I, \mathcal{C}_I, f_I),
$$

whose optimal solution is

$$
x_I^* \in
\arg\min_{x \in \mathcal{X}_I,\; \mathcal{C}_I(x)}
f_I(x).
$$

A reference implementation $C_I$ encodes $\mathcal{M}_I$ in Gurobi and can be executed directly using the default solver configuration.

An agent is provided with

$$
O_I = (N_I, C_I, D_G),
$$

where:

* $N_I$ is a natural-language description of the optimization problem and instance;
* $C_I$ is the reference Gurobi implementation of the mathematical model;
* $D_G$ is the Gurobi documentation.

The mathematical problem itself is fixed: the agent must preserve the feasible region and objective function defined by $C_I$. Its goal is instead to improve the computational process used to solve the instance.

### Agent

The agent implements a policy

$$
\pi : (N_I, C_I, D_G, H_t) \rightarrow a_t,
$$

where $H_t$ contains the interaction history up to step $t$, including previous solver interventions and, when available, feedback from previous Gurobi executions.

At each step, the agent may:

1. inspect and reason about the natural-language problem description;
2. inspect the mathematical model and reference Gurobi code;
3. consult the Gurobi documentation;
4. execute or probe the solver and inspect its output;
5. generate a solver intervention $a_t$;
6. observe the effect of the intervention and optionally refine its strategy.

### Solver Intervention Space

An intervention $a_t \in \mathcal{A}$ modifies how Gurobi searches for a solution without changing the underlying optimization problem.

The intervention space may contain

$$
\mathcal{A}
=
\mathcal{A}_{\mathrm{primal}}
\cup
\mathcal{A}_{\mathrm{search}}
\cup
\mathcal{A}_{\mathrm{config}},
$$

where

$$
\mathcal{A}_{\mathrm{primal}}
=
\{
\text{MIP starts},
\text{partial starts},
\text{variable hints},
\text{primal heuristics}
\},
$$

$$
\mathcal{A}_{\mathrm{search}}
=
\{
\text{branching priorities},
\text{branching strategies},
\text{cut strategies},
\text{solver callbacks}
\},
$$

and

$$
\mathcal{A}_{\mathrm{config}}
=
\{
\text{solver parameter configurations}
\}.
$$

The agent may choose both **which type of intervention to apply** and its **instance-specific configuration**.

### Solver Interaction

Let

$$
G(\mathcal{M}_I, a_t, \tau_t)
$$

denote running Gurobi on model $\mathcal{M}_I$ under intervention $a_t$ for a computational budget $\tau_t$.

The execution produces solver feedback

$$
y_t = G(\mathcal{M}_I, a_t, \tau_t),
$$

which may include runtime, incumbent objective, best bound, optimality gap, node count, root-relaxation information, presolve statistics, and the solver log.

The interaction history is updated as

$$
H_{t+1} = H_t \cup \{(a_t,y_t)\}.
$$

Thus, the agent can operate either in a **one-shot** setting,

$$
(N_I,C_I,D_G) \rightarrow a,
$$

or in an **iterative solver-steering** setting,

$$
(N_I,C_I,D_G)
\rightarrow a_0
\rightarrow y_0
\rightarrow a_1
\rightarrow y_1
\rightarrow \cdots.
$$

### Objective

Let $T_{\mathrm{default}}(I)$ denote the time required by the reference Gurobi implementation to satisfy a target optimality criterion, for example

$$
\operatorname{gap}(t) \leq \epsilon.
$$

For an agent policy $\pi$, let

$$
T_{\mathrm{solver}}(I,\pi)
$$

be the corresponding Gurobi solving time and

$$
T_{\mathrm{agent}}(I,\pi)
$$

the computational cost incurred by the agent.

The end-to-end cost is

$$
T_{\mathrm{E2E}}(I,\pi)
=
T_{\mathrm{agent}}(I,\pi)
+
T_{\mathrm{solver}}(I,\pi).
$$

The objective is therefore

$$
\boxed{
\pi^*
=
\arg\min_{\pi}
\mathbb{E}_{I \sim \mathcal{D}}
\left[
T_{\mathrm{E2E}}(I,\pi)
\right]
}
$$

subject to preserving the semantics of the original optimization problem.

Equivalently, performance can be expressed through end-to-end speedup:

$$
S(I,\pi)
=
\frac{
T_{\mathrm{default}}(I)
}{
T_{\mathrm{agent}}(I,\pi)
+
T_{\mathrm{solver}}(I,\pi)
}.
$$

### Research Question

> **Given a natural-language description of an optimization instance, a correct Gurobi implementation of its mathematical formulation, access to Gurobi documentation, and optionally feedback from solver executions, can an LLM agent identify and apply instance-specific solver interventions that reduce time-to-solution while preserving the original optimization problem?**

The key challenge is therefore not to solve the optimization problem directly, but to infer **how the solver should be steered for the particular instance**.
