# === CELL 5: Load V4 Agent ===
MODEL_NAME = 'gemma-4-31b-it-qat-w4a16-ct'

# V4 agent path (update dataset name if different):
SAMPLE_SUBMISSION_SRC = Path('/kaggle/input/datasets/aureliox/gemma4-agent-v4')

AGENT_DIR = WORKING_DIR / 'sample_submission'
if AGENT_DIR.exists():
    shutil.rmtree(AGENT_DIR)
shutil.copytree(SAMPLE_SUBMISSION_SRC, AGENT_DIR)


# === TASKS CELL: 15 Diagnostic Tasks ===
# Phase 1: Run ALL 15 to categorize failures
# Takes ~15 x 4 min = ~60 min max
TASKS = [
    # EASY (must fix - if these fail, prompt has a problem)
    'rich_3278',      # 176ch patch, 1216ch desc - TINY fix
    'rich_2943',      # 354ch patch, 473ch desc
    'rich_3518',      # 494ch patch, 658ch desc
    'rich_3296',      # 457ch patch, 818ch desc
    'rich_3882',      # 459ch patch, 652ch desc
    # MEDIUM (core test)
    'fastapi_15588',  # 1825ch patch - PREVIOUSLY TESTED (V2 failed on this)
    'fastapi_15589',  # 635ch patch
    'requests_7433',  # 684ch patch
    'requests_7427',  # 685ch patch
    'requests_7309',  # 1194ch patch
    # SPARSE/HARD (learn from failure)
    'requests_7502',  # 604ch patch, 67ch desc - ultra sparse
    'rich_4077',      # 231ch patch, 66ch desc - "proxy isatty"
    'rich_4079',      # 570ch patch, 71ch desc
    'rich_4076',      # 714ch patch, 71ch desc
    'fastapi_15280',  # 2605ch patch, 64ch desc
]

# If you want to run just 5 first (quick test ~20 min):
TASKS_QUICK = [
    'rich_3278',      # easiest task in the set
    'rich_2943',      # easy
    'fastapi_15588',  # medium - V2 failed this one
    'requests_7502',  # sparse
    'rich_4077',      # sparse - "proxy isatty"
]
