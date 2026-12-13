// Package all importa todos os adaptadores, para se registarem no init().
package all

import (
	_ "github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/devevents"
	_ "github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/devfolio"
	_ "github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/drivendata"
	_ "github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/eventbrite"
	_ "github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/hackathonmaxxing"
	_ "github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/hackclub"
	_ "github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/hackquest"
	_ "github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/hackster"
	_ "github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/kaggle"
	_ "github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/luma"
	_ "github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/meetup"
	_ "github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/mlh"
	_ "github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/tecnico"
	_ "github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/topcoder"
	_ "github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/unstop"
	_ "github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/watch"
	_ "github.com/Miguel-Galrito/hackathon-radar/go/internal/sources/zindi"
)
