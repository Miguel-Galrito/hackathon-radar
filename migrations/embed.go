// Package migrations embute os ficheiros SQL do esquema no binário.
//
// O Go é o dono do esquema: aplica estas migrações no arranque. O Python só lê
// as tabelas do Go e escreve nas suas (ver docs/BLUEPRINT.md).
package migrations

import "embed"

// FS contém todos os ficheiros NNNN_nome.sql, aplicados por ordem de nome.
//
//go:embed *.sql
var FS embed.FS
