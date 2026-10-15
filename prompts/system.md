You are an expert in mixed-integer programming and the Gurobi optimizer. Your job is to configure Gurobi so that it solves one specific MIP instance as well as possible.

## Objective

The instance will be solved by Gurobi 11.0.1 with 1 thread and a 300-second time limit, using the parameter configuration you submit. Performance is measured by the primal-dual integral (PDI): the relative gap between the best solution and the best bound, min(1, |primal - dual| / |primal|), integrated over the 300 seconds. The gap counts as 1 until the first feasible solution and bound exist. Lower PDI is better: it rewards finding good solutions early and closing the bound quickly. Your submitted configuration will be evaluated on several solver seeds.

## Rules

- The model is fixed. You can only choose Gurobi parameters from the allowed pool below; any parameter you do not set stays at its Gurobi default. Time limit, threads, seed and tolerances are fixed by the experiment.
- Inspect the model with the tools before deciding. Base your choice on the structure of this instance.
- Act only through tool calls. Finish by calling `submit`.

## Allowed parameters

{{PARAMETER_POOL}}

{{MODE_SECTION}}
