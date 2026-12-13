#!/usr/bin/env bash
# Cifra e decifra a base SQLite que persiste entre runs na cache do Actions (D64).
#
# O repo é público e uma pull request de um fork consegue restaurar as caches do
# main. A base tem dados de fontes que não se podem publicar (Kaggle, MLH…), por
# isso só vai para a cache cifrada, com uma chave que só existe nos GitHub Secrets
# (RADAR_DB_KEY). Os forks não recebem segredos.
#
# Uso (a chave vem sempre do ambiente, nunca da linha de comando):
#   RADAR_DB_KEY=... bash scripts/base-cifrada.sh pack   out/radar.db out/radar.db.gz.enc
#   RADAR_DB_KEY=... bash scripts/base-cifrada.sh unpack out/radar.db.gz.enc out/radar.db
#
# Formato: gzip -9 e depois AES-256-CBC com PBKDF2 (openssl enc). O gzip vem antes
# porque um ficheiro cifrado já não comprime. O CRC do gzip apanha uma chave errada
# ou um ficheiro estragado ao decifrar.
#
# Uma chave nova: openssl rand -base64 32 (guarda uma cópia fora do GitHub, por
# exemplo no gestor de palavras-passe: sem ela, uma base exportada não se abre).
set -euo pipefail

usage() {
	echo "uso: RADAR_DB_KEY=... $0 pack|unpack ORIGEM DESTINO" >&2
	exit 2
}

[ $# -eq 3 ] || usage
cmd=$1 src=$2 dst=$3

if [ -z "${RADAR_DB_KEY:-}" ]; then
	echo "falta RADAR_DB_KEY no ambiente" >&2
	exit 2
fi

# -pass env: lê a chave do ambiente, para ela nunca aparecer na lista de processos.
cipher=(openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -md sha256 -pass env:RADAR_DB_KEY)

sha() { openssl dgst -sha256 -r | cut -d" " -f1; }

tmp="$dst.tmp"
trap 'rm -f "$tmp"' EXIT
mkdir -p "$(dirname "$dst")"

case $cmd in
pack)
	[ -f "$src" ] || { echo "a base $src não existe" >&2; exit 1; }
	# Um -journal ao lado da base quer dizer uma transação a meio: a cópia sem ele
	# podia ficar estragada. Abrir a base (ex.: PRAGMA quick_check) desfaz o journal.
	if [ -e "$src-journal" ]; then
		echo "$src-journal existe (transação a meio); abre a base primeiro" >&2
		exit 1
	fi
	gzip -9 -c "$src" | "${cipher[@]}" -salt -out "$tmp"
	# Confirma que o que vai para a cache decifra para a mesma base.
	want=$(sha <"$src")
	got=$("${cipher[@]}" -d -in "$tmp" | gzip -dc | sha)
	if [ "$want" != "$got" ]; then
		echo "a base cifrada não decifra para a original" >&2
		exit 1
	fi
	mv -f "$tmp" "$dst"
	echo "pack: $(wc -c <"$src") B → $(wc -c <"$dst") B cifrados em $dst"
	;;
unpack)
	[ -f "$src" ] || { echo "$src não existe" >&2; exit 1; }
	if ! "${cipher[@]}" -d -in "$src" | gzip -dc >"$tmp"; then
		echo "não consegui decifrar $src: a RADAR_DB_KEY mudou ou o ficheiro está estragado." >&2
		echo "Para recomeçar com uma base nova, apaga as caches radar-db-v1-* (gh cache delete)." >&2
		exit 1
	fi
	mv -f "$tmp" "$dst"
	echo "unpack: $(wc -c <"$dst") B em $dst"
	;;
*)
	usage
	;;
esac
