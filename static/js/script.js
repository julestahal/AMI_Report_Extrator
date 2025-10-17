document.addEventListener('DOMContentLoaded', function() {
    // Set default date to today
    const today = new Date();
    const formattedDate = today.toISOString().split('T')[0];
    document.getElementById('readingsDate').value = formattedDate;
    
    const form = document.getElementById('extractionForm');
    const progressSection = document.getElementById('progressSection');
    const resultsSection = document.getElementById('resultsSection');
    const progressBar = document.getElementById('progressBar');
    const progressText = document.getElementById('progressText');
    const progressPercent = document.getElementById('progressPercent');
    const statusMessage = document.getElementById('statusMessage');
    const resultsTable = document.getElementById('resultsTable');
    const resultsSummary = document.getElementById('resultsSummary');
    const downloadBtn = document.getElementById('downloadBtn');
    
    // File upload handling
    const fileUpload = document.querySelector('.file-upload');
    const fileInput = document.getElementById('csvFile');
    
    fileUpload.addEventListener('dragover', function(e) {
        e.preventDefault();
        this.style.borderColor = '#3498db';
        this.style.backgroundColor = '#f8f9fa';
    });
    
    fileUpload.addEventListener('dragleave', function() {
        this.style.borderColor = '#ddd';
        this.style.backgroundColor = 'transparent';
    });
    
    fileUpload.addEventListener('drop', function(e) {
        e.preventDefault();
        this.style.borderColor = '#ddd';
        this.style.backgroundColor = 'transparent';
        
        if (e.dataTransfer.files.length) {
            fileInput.files = e.dataTransfer.files;
            updateFileUploadText();
        }
    });
    
    fileInput.addEventListener('change', updateFileUploadText);
    
    function updateFileUploadText() {
        if (fileInput.files.length) {
            const file = fileInput.files[0];
            fileUpload.querySelector('p:first-of-type').textContent = `Selected file: ${file.name}`;
            fileUpload.querySelector('p:last-of-type').innerHTML = `<strong>Click to change</strong>`;
        }
    }
    
    // Form submission
    form.addEventListener('submit', function(e) {
        e.preventDefault();
        
        // Validate form
        const date = document.getElementById('readingsDate').value;
        const csvFile = document.getElementById('csvFile').files[0];
        
        if (!date || !csvFile) {
            showStatus('Please fill all required fields', 'error');
            return;
        }
        
        // Get time values (optional)
        const timeStart = document.getElementById('timeStart').value || '00:00';
        const timeEnd = document.getElementById('timeEnd').value || '23:59';
        
        // Start extraction process
        startExtraction(date, timeStart, timeEnd, csvFile);
    });
    
    function startExtraction(date, timeStart, timeEnd, csvFile) {
        // Show progress section
        progressSection.style.display = 'block';
        resultsSection.style.display = 'none';
        
        // Disable form
        document.getElementById('extractBtn').disabled = true;
        
        // Show processing status
        showStatus('Starting data extraction process...', 'processing');
        
        // Create FormData to send to server
        const formData = new FormData();
        formData.append('file', csvFile);
        formData.append('readingsDate', date);
        formData.append('timeStart', timeStart);
        formData.append('timeEnd', timeEnd);
        
        // Send request to backend
        fetch('/api/extract', {
            method: 'POST',
            body: formData
        })
        .then(response => {
            console.log('Response status:', response.status);
            if (!response.ok) {
                throw new Error('Server error: ' + response.status);
            }
            return response.json();
        })
        .then(data => {
            console.log('Response data:', data);
            if (data.success) {
                showStatus(data.message, 'success');
                displayResults(data.results, data.downloadUrl);
            } else {
                showStatus('Error: ' + data.error, 'error');
            }
            document.getElementById('extractBtn').disabled = false;
        })
        .catch(error => {
            console.error('Error:', error);
            showStatus('Request failed: ' + error.message, 'error');
            document.getElementById('extractBtn').disabled = false;
        });
    }
    
    function displayResults(results, downloadUrl) {
        resultsSection.style.display = 'block';
        
        // Update results summary
        resultsSummary.textContent = `Showing ${results.length} modules`;
        
        // Populate results table
        const tbody = resultsTable.querySelector('tbody');
        tbody.innerHTML = '';
        
        results.forEach(item => {
            const row = document.createElement('tr');
            row.innerHTML = `
                <td>${item.serialNumber}</td>
                <td>${item.online}</td>
                <td>${item.onlineSince || ''}</td>
                <td>${item.lastSeenOnline || ''}</td>
                <td>${item.latitude || ''}</td>
                <td>${item.longitude || ''}</td>
                <td>${item.servicePointID || ''}</td>
                <td>${item.meterSerial || ''}</td>
                <td>${item.volumeOffset || ''}</td>
                <td>${item.readObtained || ''}</td>
                <td>${item.readVolume || ''}</td>
                <td>${item.readFlow || ''}</td>
                <td>${item.lastReadObtained || ''}</td>
                <td>${item.lastReadVolume || ''}</td>
                <td>${item.lastReadFlow || ''}</td>
            `;
            tbody.appendChild(row);
        });
        
        // Set up download button
        downloadBtn.onclick = function() {
            window.location.href = downloadUrl;
        };
    }
    
    function showStatus(message, type) {
        statusMessage.textContent = message;
        statusMessage.className = 'status-message';
        
        switch (type) {
            case 'success':
                statusMessage.classList.add('status-success');
                break;
            case 'error':
                statusMessage.classList.add('status-error');
                break;
            case 'processing':
                statusMessage.classList.add('status-processing');
                break;
        }
        
        statusMessage.style.display = 'block';
        
        // Auto-hide success messages after 5 seconds
        if (type === 'success') {
            setTimeout(() => {
                statusMessage.style.display = 'none';
            }, 5000);
        }
    }
});