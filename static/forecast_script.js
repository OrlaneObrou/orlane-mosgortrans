Chart.defaults.color = '#8a5a44';

const chartData = JSON.parse(document.getElementById('chart-data').textContent);

new Chart(document.getElementById('hoursChart'), {
    type: 'bar',
    data: {
        labels: chartData.hours,
        datasets: [
            {
                label: 'Вчера (факт)',
                data: chartData.yesterday,
                backgroundColor: 'rgba(198, 93, 46, 0.6)'
            },
            {
                label: 'Завтра (прогноз)',
                type: 'line',
                data: chartData.tomorrow,
                borderColor: 'rgba(76, 140, 90, 1)',
                backgroundColor: 'rgba(76, 140, 90, 0.2)',
                tension: 0.3
            }
        ]
    },
    options: { responsive: true }
});

new Chart(document.getElementById('routesChart'), {
    type: 'bar',
    data: {
        labels: chartData.routes,
        datasets: [
            {
                label: 'Вчера (факт)',
                data: chartData.routes_yesterday,
                backgroundColor: 'rgba(198, 93, 46, 0.6)'
            },
            {
                label: 'Завтра (прогноз)',
                data: chartData.routes_tomorrow,
                backgroundColor: 'rgba(76, 140, 90, 0.6)'
            }
        ]
    },
    options: { responsive: true }
});
