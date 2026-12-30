package main

import (
	"example.com/aria/aria"
	"fmt"
	"log"
)

func main() {
	engine, err := aria.New()
	if err != nil {
		log.Fatal(err)
	}
	defer engine.Close()
	result, err := engine.Call(map[string]interface{}{
		"op": "audio_info", "samples": []float64{0, 0.5}, "sample_rate": 2,
	})
	if err != nil {
		log.Fatal(err)
	}
	fmt.Println(string(result))
}
