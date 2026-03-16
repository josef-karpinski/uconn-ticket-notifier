output "lambda_name" {
  value = aws_lambda_function.checker.function_name
}

output "schedule_name" {
  value = aws_scheduler_schedule.checker.name
}

output "config_parameter_name" {
  value = aws_ssm_parameter.config.name
}

output "state_parameter_name" {
  value = aws_ssm_parameter.state.name
}
