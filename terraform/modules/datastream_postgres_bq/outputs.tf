output "stream_id" {
  description = "Stream id, or null when the stream is switched off."
  value       = one(google_datastream_stream.this[*].stream_id)
}
