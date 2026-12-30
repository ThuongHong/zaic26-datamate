# Sourced by kaggle_run.sh / kaggle_wait.sh. Loads .env: account 1 = KAGGLE_USERNAME + KAGGLE_API_TOKEN,
# account N = KAGGLE_USERNAME_N + KAGGLE_API_TOKEN_N (template: scripts/kaggle-accounts.example).
set -a; . ./.env; set +a
KAGGLE_USERNAME_1=${KAGGLE_USERNAME_1:-${KAGGLE_USERNAME:-}} KAGGLE_API_TOKEN_1=${KAGGLE_API_TOKEN_1:-${KAGGLE_API_TOKEN:-}}
KAGGLE_DATA_OWNER=${KAGGLE_DATA_OWNER:-$KAGGLE_USERNAME_1}  # owns the private dataset datamate-data
kaggle_accounts=""  # accounts with both fields filled, in order
for n in $(compgen -v | sed -n 's/^KAGGLE_USERNAME_\([0-9][0-9]*\)$/\1/p' | sort -n); do
  u=KAGGLE_USERNAME_$n t=KAGGLE_API_TOKEN_$n
  if [ -n "${!u:-}" ] && [ -n "${!t:-}" ]; then kaggle_accounts="$kaggle_accounts $n"; fi
done
: "${kaggle_accounts:?no Kaggle account in .env (KAGGLE_USERNAME + KAGGLE_API_TOKEN)}"
kaggle_use() {  # kaggle_use N: export account N's credentials for the kaggle CLI
  local u=KAGGLE_USERNAME_$1 t=KAGGLE_API_TOKEN_$1
  export KAGGLE_ACCOUNT=$1 KAGGLE_USERNAME=${!u:?no KAGGLE_USERNAME_$1 in .env} KAGGLE_API_TOKEN=${!t:?no KAGGLE_API_TOKEN_$1 in .env}
}
